from django.contrib import messages
from django.db import IntegrityError, transaction

CONFLICT_MESSAGE = (
    "This record could not be saved because it conflicts with an existing one "
    "(for example, a duplicate). Please check your input."
)


def save_form_atomically(request, form, success_message):
    """Validate, then save inside one database transaction.

    Returns True on success. On failure it adds messages and form errors and returns False,
    so the view can simply re-render the form. An IntegrityError (for example two people
    saving the same schedule at the same moment) becomes a normal form error, not a crash.
    """
    if not form.is_valid():
        messages.error(request, "Please correct the errors below.")
        return False
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        form.add_error(None, CONFLICT_MESSAGE)
        messages.error(request, "Please correct the errors below.")
        return False
    messages.success(request, success_message)
    return True