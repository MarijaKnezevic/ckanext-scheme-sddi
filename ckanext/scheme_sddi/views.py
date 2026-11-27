# coding: utf8
import ckan.lib.captcha as captcha
import ckan.lib.helpers as h
import ckan.lib.mailer as mailer
import ckan.lib.navl.dictization_functions as dictization_functions
import ckan.logic as logic
import ckan.model as model
import ckan.plugins.toolkit as tk

import json

from flask import Blueprint, request


from logging import getLogger

log = getLogger(__name__)

DataError = dictization_functions.DataError
unflatten = dictization_functions.unflatten

render = tk.render
_ = tk._


blueprint = Blueprint('restricted', __name__)


def _current_user_name():
    """Name of the logged-in user, or '' (CKAN 2.9 to 2.12)."""
    current_user = getattr(tk, 'current_user', None)  # CKAN 2.10+
    if current_user is not None:
        return getattr(current_user, 'name', None) or ''
    return getattr(tk.g, 'user', None) or ''  # CKAN 2.9


def restricted_request_access_form(package_id, resource_id, data=None, errors=None, error_summary=None):
    """Redirects to form."""
    try:
        context = {'model': model, "session": model.Session,
                   'user': _current_user_name()}
        logic.check_access('site_read', context)
    except logic.NotAuthorized:
        tk.abort(401, _('Not authorized to see this page'))

    user_id = _current_user_name()
    if not user_id:
        tk.abort(401, _('Access request form is available to logged in users only.'))

    context = {'model': model,
               'session': model.Session,
               'user': user_id,
               'save': 'save' in request.form}

    data = data or {}
    errors = errors or {}
    error_summary = error_summary or {}

    if (context['save']) and not data and not errors:
        return _send_request(context)

    if not data:
        data['package_id'] = package_id
        data['resource_id'] = resource_id

        try:
            user = tk.get_action('user_show')(context, {'id': user_id})
            data['user_id'] = user_id
            data['user_name'] = user.get('display_name', user_id)
            data['user_email'] = user.get('email', '')

            resource_name = ''

            pkg = tk.get_action('package_show')(context, {'id': package_id})
            data['package_name'] = pkg.get('name')
            resources = pkg.get('resources', [])
            for resource in resources:
                if resource['id'] == resource_id:
                    resource_name = resource['name']
                    break
            else:
                tk.abort(404, 'Dataset resource not found')
            # get mail
            contact_details = _get_contact_details(pkg)
        except tk.ObjectNotFound:
            tk.abort(404, tk._('Dataset not found'))
        except Exception as e:
            log.warning('Exception Request Form: ' + repr(e))
            tk.abort(404, tk._(u'Exception retrieving dataset for the form ({})').format(str(e)))
        except Exception:
            tk.abort(404, tk._('Unknown exception retrieving dataset for the form'))

        data['resource_name'] = resource_name
        data['maintainer_email'] = contact_details.get('contact_email', '')
        data['maintainer_name'] = contact_details.get('contact_name', '')
    else:
        pkg = data.get('pkg_dict', {})

    extra_vars = {
        'pkg_dict': pkg, 'data': data,
        'errors': errors, 'error_summary': error_summary}
    return render(
        'restricted/restricted_request_access_form.html',
        extra_vars=extra_vars)


def _send_request_mail(data):
    success = False
    try:

        # Flask endpoint names; the Pylons-style action= arguments no longer
        # resolve on CKAN 2.10+.
        resource_link = tk.url_for(
            'resource.read',
            id=data.get('package_name'),
            resource_id=data.get('resource_id'))

        resource_edit_link = tk.url_for(
            'resource.edit',
            id=data.get('package_name'),
            resource_id=data.get('resource_id'))

        extra_vars = {
            'site_title': tk.config.get('ckan.site_title'),
            'site_url': tk.config.get('ckan.site_url'),
            'maintainer_name': data.get('maintainer_name', 'Maintainer'),
            'user_id': data.get('user_id', 'the user id'),
            'user_name': data.get('user_name', ''),
            'user_email': data.get('user_email', ''),
            'resource_name': data.get('resource_name', ''),
            'resource_link': tk.config.get('ckan.site_url') + resource_link,
            'resource_edit_link': tk.config.get('ckan.site_url') + resource_edit_link,
            'package_name': data.get('resource_name', ''),
            'message': data.get('message', ''),
            'admin_email_to': tk.config.get('email_to', 'email_to_undefined')}

        mail_template = 'restricted/emails/restricted_access_request.txt'
        body = render(mail_template, extra_vars)

        subject = \
            _('Access Request to resource {0} ({1}) from {2}').format(
                data.get('resource_name', ''),
                data.get('package_name', ''),
                data.get('user_name', ''))

        email_dict = {
            data.get('maintainer_email'): extra_vars.get('maintainer_name'),
            extra_vars.get('admin_email_to'): '{} Admin'.format(extra_vars.get('site_title'))}

        headers = {
            'CC': ",".join(email_dict.keys()),
            'reply-to': data.get('user_email')}

        # CC doesn't work and mailer cannot send to multiple addresses
        for email, name in email_dict.items():
            mailer.mail_recipient(recipient_name=name, recipient_email=email, subject='Fwd: ' + subject, body=body,
                                  body_html=None, headers=headers)

        # Special copy for the user (no links)
        email = data.get('user_email')
        name = data.get('user_name', 'User')

        extra_vars['resource_link'] = '[...]'
        extra_vars['resource_edit_link'] = '[...]'
        body = render('restricted/emails/restricted_access_request.txt', extra_vars)

        body_user = _(
            'Please find below a copy of the access '
            'request mail sent. \n\n >> {}'
        ).format(body.replace("\n", "\n >> "))

        mailer.mail_recipient(recipient_name=name, recipient_email=email, subject='Fwd: ' + subject, body=body_user,
                              body_html=None, headers=headers)
        success = True

    except mailer.MailerException as mailer_exception:
        log.error('Can not access request mail after registration.')
        log.error(mailer_exception)

    return success


def _send_request(context):
    try:
        data_dict = logic.clean_dict(unflatten(
            logic.tuplize_dict(logic.parse_params(request.form))))

        captcha.check_recaptcha(request)

    except logic.NotAuthorized:
        tk.abort(401, _('Not authorized to see this page'))
    except captcha.CaptchaError:
        error_msg = _('Bad Captcha. Please try again.')
        h.flash_error(error_msg)
        return restricted_request_access_form(
            package_id=data_dict.get('package_name'),
            resource_id=data_dict.get('resource'),
            data=data_dict)

    try:
        pkg = tk.get_action('package_show')(
            context, {'id': data_dict.get('package_name')})
        data_dict['pkg_dict'] = pkg
    except tk.ObjectNotFound:
        tk.abort(404, _('Dataset not found'))
    except Exception:
        tk.abort(404, _('Exception retrieving dataset to send mail'))

    # Validation
    errors = {}
    error_summary = {}

    if (data_dict['message'] == ''):
        msg = _('Missing Value')
        errors['message'] = [msg]
        error_summary['message'] = msg

    if len(errors) > 0:
        return restricted_request_access_form(
            data=data_dict,
            errors=errors,
            error_summary=error_summary,
            package_id=data_dict.get('package-name'),
            resource_id=data_dict.get('resource'))

    success = _send_request_mail(data_dict)

    return render(
        'restricted/restricted_request_access_result.html',
        extra_vars={'data': data_dict, 'pkg_dict': pkg, 'success': success})


def _get_contact_details(pkg_dict):
    contact_email = ""
    contact_name = ""
    # Maintainer as Composite field
    try:
        contact_email = json.loads(
            pkg_dict.get('maintainer', '{}')).get('email', '')
        contact_name = json.loads(
            pkg_dict.get('maintainer', '{}')).get('name', 'Dataset Maintainer')
    except Exception:
        pass
    # Maintainer Directly defined
    if not contact_email:
        contact_email = pkg_dict.get('maintainer_email', '')
        contact_name = pkg_dict.get('maintainer', 'Dataset Maintainer')
    # 1st Author Directly defined
    if not contact_email:
        contact_email = pkg_dict.get('author_email', '')
        contact_name = pkg_dict.get('author', '')
    # First Author from Composite Repeating
    if not contact_email:
        try:
            author = json.loads(pkg_dict.get('author'))[0]
            contact_email = author.get('email', '')
            contact_name = author.get('name', 'Dataset Maintainer')
        except Exception:
            pass
    # CKAN instance Admin
    if not contact_email:
        contact_email = tk.config.get('email_to', 'email_to_undefined')
        contact_name = 'CKAN Admin'
    return {'contact_email': contact_email, 'contact_name': contact_name}


blueprint.add_url_rule(
    u"/dataset/<package_id>/restricted_request_access/<resource_id>",
    u"restricted_request_access",
    restricted_request_access_form,
    methods=[u'GET', u'POST'])
