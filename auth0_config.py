"""
Auth0 Configuration for Braces on College
"""

import os
from authlib.integrations.flask_client import OAuth

# Auth0 Configuration
AUTH0_DOMAIN = os.environ.get("AUTH0_DOMAIN")
AUTH0_CLIENT_ID = os.environ.get("AUTH0_CLIENT_ID")
AUTH0_CLIENT_SECRET = os.environ.get("AUTH0_CLIENT_SECRET")
AUTH0_CALLBACK_URL = os.environ.get("AUTH0_CALLBACK_URL")
AUTH0_AUDIENCE = os.environ.get("AUTH0_AUDIENCE")

# Auth0 URLs
AUTH0_AUTHORIZATION_URL = f'https://{os.environ.get("AUTH0_DOMAIN")}/authorize'
AUTH0_TOKEN_URL = f'https://{os.environ.get("AUTH0_DOMAIN")}/oauth/token'
AUTH0_USERINFO_URL = f'https://{os.environ.get("AUTH0_DOMAIN")}/userinfo'
AUTH0_LOGOUT_URL = f'https://{os.environ.get("AUTH0_DOMAIN")}/v2/logout'

# Scopes
AUTH0_SCOPES = 'openid profile email read:current_user'

def init_auth0(app):
    """
    Initialize Auth0 OAuth client
    """
    oauth = OAuth(app)
    
    auth0 = oauth.register(
        'auth0',
        client_id=AUTH0_CLIENT_ID,
        client_secret=AUTH0_CLIENT_SECRET,
        # Use explicit endpoints and disable all metadata discovery
        authorize_url=f'https://{os.environ.get("AUTH0_DOMAIN")}/authorize',
        access_token_url=f'https://{os.environ.get("AUTH0_DOMAIN")}/oauth/token',
        api_base_url=f'https://{os.environ.get("AUTH0_DOMAIN")}/',
        client_kwargs={
            'scope': AUTH0_SCOPES,
        },
        # Completely disable server metadata discovery
        server_metadata_url=None,
        jwks_uri=None,
        # Force explicit configuration
        fetch_token_kwargs=None
    )
    
    # Override the metadata loading to prevent any discovery
    auth0._server_metadata = {}
    auth0._server_metadata_url = None
    
    return auth0
