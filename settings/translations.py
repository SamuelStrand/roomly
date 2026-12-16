from django.utils.translation import gettext_noop, ngettext_lazy

# Keep these library messages when we run makemessages.
ADMIN_AND_TOKEN_MESSAGES = (
    gettext_noop("All applications"),
    gettext_noop("Type to search"),
    gettext_noop("Search apps and models..."),
    gettext_noop("Apply Filters"),
    gettext_noop("Reset filters"),
    gettext_noop("Filters"),
    gettext_noop("Run"),
    gettext_noop("Add row"),
    gettext_noop("Light"),
    gettext_noop("Dark"),
    gettext_noop("System"),
    gettext_noop("Go back"),
    gettext_noop("No results found"),
    gettext_noop("Nothing matched your search"),
    gettext_noop("Recent searches"),
    gettext_noop("No data"),
    gettext_noop(
        "This page yielded into no results. Create a new item or reset your filters."
    ),
    gettext_noop("Available shortcuts"),
    gettext_noop("General"),
    gettext_noop("Global shortcuts"),
    gettext_noop("Changelist shortcuts"),
    gettext_noop("Command tool shortcuts"),
    gettext_noop("Open command tool"),
    gettext_noop("Open shortcuts list"),
    gettext_noop("Toggle sidebar"),
    gettext_noop("Toggle dark/light mode"),
    gettext_noop("Toggle filter"),
    gettext_noop("Toggle password visibility"),
    gettext_noop("Create new record"),
    gettext_noop("Navigate"),
    gettext_noop("Open selection"),
    gettext_noop("Open selection in new tab"),
    gettext_noop("Close"),
    gettext_noop("Select"),
    gettext_noop("Next"),
    gettext_noop("Previous"),
    gettext_noop("Cancel"),
    gettext_noop("Submit"),
    gettext_noop("Return to site"),
    gettext_noop("This item will be deleted."),
    gettext_noop("You have been successfully logged out from the administration"),
    gettext_noop("Forgotten your password or username?"),
    gettext_noop(
        "After you've created a user, you’ll be able to edit more user options."
    ),
    gettext_noop("Summary"),
    gettext_noop("Objects"),
    gettext_noop("You don’t have permission to view or edit anything."),
    gettext_noop(
        "This object doesn’t have a change history. It probably wasn’t added "
        "via this admin site."
    ),
    gettext_noop("Recent actions"),
    gettext_noop("Yes, I’m sure"),
    gettext_noop("No, take me back"),
    gettext_noop("View"),
    gettext_noop("Remove from sorting"),
    gettext_noop("Toggle sorting"),
    gettext_noop("Show counts"),
    gettext_noop("Hide counts"),
    gettext_noop("Save and view"),
    gettext_noop("Clear all filters"),
    gettext_noop(
        "Please enter your old password, for security’s sake, and then enter "
        "your new password twice so we can verify you typed it in correctly."
    ),
    gettext_noop("Select %s to change"),
    gettext_noop("Given token not valid for any token type"),
    gettext_noop("Token is invalid"),
    gettext_noop("Token is expired"),
    gettext_noop("Token has wrong type"),
    gettext_noop("Authorization header must contain two space-delimited values"),
    gettext_noop("Select record"),
    gettext_noop("Select all objects on this page for an action"),
    gettext_noop("Sorting priority: %(priority_number)s"),
    gettext_noop("Models in the %(name)s application"),
    gettext_noop("Date"),
    gettext_noop("Select action"),
    gettext_noop("Select action to run"),
    gettext_noop("Click to cancel"),
    gettext_noop("Welcome back to"),
    gettext_noop("Authentication and Authorization"),
    gettext_noop("Thanks for spending some quality time with the web site today."),
    gettext_noop("Empty"),
    gettext_noop("Not empty"),
    gettext_noop("Enter the same password as before, for verification."),
    gettext_noop(
        "Hold down “Control”, or “Command” on a Mac, to select more than one."
    ),
    gettext_noop("Specific permissions for this user."),
    gettext_noop(
        "The groups this user belongs to. A user will get all "
        "permissions granted to each of their groups."
    ),
    gettext_noop("Your password can’t be a commonly used password."),
    gettext_noop("Your password can’t be entirely numeric."),
    gettext_noop(
        "Your password can’t be too similar to your other personal information."
    ),
    gettext_noop("Add another %(model)s"),
    gettext_noop("View selected %(model)s"),
    gettext_noop("Change selected %(model)s"),
    ngettext_lazy(
        "Your password must contain at least %(min_length)d character.",
        "Your password must contain at least %(min_length)d characters.",
        "min_length",
    ),
)
