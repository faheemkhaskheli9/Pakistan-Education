from .middleware import SESSION_KEY


def login_staff(client, user):
    """Log a staff user in as if they had passed two-step login."""
    client.force_login(user)
    session = client.session
    session[SESSION_KEY] = True
    session.save()
