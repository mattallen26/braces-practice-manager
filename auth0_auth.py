"""
Auth0 Authentication Module for Braces on College
"""

from flask import session, redirect, url_for, request, jsonify
from auth0_config import AUTH0_DOMAIN, AUTH0_LOGOUT_URL, AUTH0_CLIENT_ID, AUTH0_USERINFO_URL, AUTH0_TOKEN_URL, AUTH0_CLIENT_SECRET
import requests
import urllib.parse
import secrets

VALID_ROLES = ('admin', 'staff')

def get_user_role(auth0_user):
    """
    Return 'admin', 'staff', or None if the user has no recognized role.

    Only reads places that users can't edit themselves. user_metadata is
    left out on purpose: Auth0 lets users change their own.
    """
    auth0_user = auth0_user or {}
    app_metadata = auth0_user.get('app_metadata') or {}
    sources = [
        auth0_user.get('auth0_roles'),
        app_metadata.get('roles'),
        (app_metadata.get('authorization') or {}).get('roles'),
        auth0_user.get(f'https://{AUTH0_DOMAIN}/roles'),
    ]
    for roles in sources:
        if roles:
            if isinstance(roles, str):
                roles = [roles]
            names = {str(role).strip().lower() for role in roles}
            return next((role for role in VALID_ROLES if role in names), None)
    return None

class Auth0Auth:
    def __init__(self, auth0_client):
        self.auth0 = auth0_client
        self.domain = AUTH0_DOMAIN
        self.logout_url = AUTH0_LOGOUT_URL
        self.client_id = AUTH0_CLIENT_ID
        self.userinfo_url = AUTH0_USERINFO_URL
        self.token_url = AUTH0_TOKEN_URL
        self.client_secret = AUTH0_CLIENT_SECRET
    
    def login(self):
        """
        Redirect to Auth0 login
        """
        # Clear any existing Auth0 state to prevent conflicts
        for key in list(session.keys()):
            if key.startswith('_state_auth0_') or key == 'auth0_state':
                session.pop(key, None)
        
        # Generate a unique state parameter to prevent CSRF attacks
        state = secrets.token_urlsafe(32)
        session['auth0_state'] = state
        
        # Use explicit callback URL from environment variable
        from auth0_config import AUTH0_CALLBACK_URL
        callback_url = AUTH0_CALLBACK_URL or url_for('auth0_callback', _external=True)
        
        return self.auth0.authorize_redirect(
            redirect_uri=callback_url,
            state=state
        )
    
    def callback(self):
        """
        Handle Auth0 callback
        """
        try:
            # Check for Auth0 error parameters
            error = request.args.get('error')
            if error:
                error_description = request.args.get('error_description', 'Unknown error')
                return f"Auth0 Error: {error} - {error_description}", 400
            
            # Get the authorization code and state from the callback
            code = request.args.get('code')
            state = request.args.get('state')
            
            if not code:
                return "Missing authorization code", 400
            
            # Debug: Print state information
            print(f"DEBUG: Received state: {state}")
            print(f"DEBUG: Session state: {session.get('auth0_state')}")
            
            # Verify state parameter
            if not state or state != session.get('auth0_state'):
                return f"Invalid state parameter. Received: {state}, Expected: {session.get('auth0_state')}", 400
            
            # Clear the state from session to prevent reuse
            session.pop('auth0_state', None)
            
            # Exchange authorization code for access token
            from auth0_config import AUTH0_CALLBACK_URL
            callback_url = AUTH0_CALLBACK_URL or url_for('auth0_callback', _external=True)
            
            token_data = {
                'grant_type': 'authorization_code',
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'code': code,
                'redirect_uri': callback_url
            }
            
            token_response = requests.post(self.token_url, data=token_data)
            token_response.raise_for_status()
            token_info = token_response.json()
            
            # Get user information
            headers = {'Authorization': f"Bearer {token_info['access_token']}"}
            user_response = requests.get(self.userinfo_url, headers=headers)
            user_response.raise_for_status()
            user_info = user_response.json()
            
            # Get user roles from Management API
            try:
                # Use Management API to get user roles
                mgmt_token_url = f"https://{self.domain}/oauth/token"
                mgmt_token_data = {
                    'client_id': self.client_id,
                    'client_secret': self.client_secret,
                    'audience': f'https://{self.domain}/api/v2/',
                    'grant_type': 'client_credentials'
                }
                
                mgmt_token_response = requests.post(mgmt_token_url, data=mgmt_token_data)
                mgmt_token_response.raise_for_status()
                mgmt_token_info = mgmt_token_response.json()
                
                # Get user roles
                mgmt_headers = {'Authorization': f"Bearer {mgmt_token_info['access_token']}"}
                user_id = user_info['sub']
                roles_url = f"https://{self.domain}/api/v2/users/{user_id}/roles"
                roles_response = requests.get(roles_url, headers=mgmt_headers)
                
                if roles_response.status_code == 200:
                    roles_data = roles_response.json()
                    user_info['auth0_roles'] = [role['name'] for role in roles_data]
                    print(f"DEBUG: Found Auth0 roles: {user_info['auth0_roles']}")
                else:
                    print(f"DEBUG: Could not fetch roles: {roles_response.status_code}")
                    user_info['auth0_roles'] = []
            except Exception as e:
                print(f"DEBUG: Error fetching roles: {e}")
                user_info['auth0_roles'] = []
            
            # Drop any earlier user's database token before setting up this one
            session.pop('supabase_token', None)
            
            # No role means no access, so don't issue a database token
            role = get_user_role(user_info)
            if role is None:
                session['auth0_user'] = user_info
                return redirect(url_for('dashboard'))
            
            # Generate Supabase JWT from Auth0 token
            print(f"DEBUG: Attempting to generate Supabase JWT...")
            print(f"DEBUG: Auth0 access token: {token_info['access_token'][:50]}...")
            
            try:
                from auth0_jwt_handler import auth0_jwt_handler
                print(f"DEBUG: JWT handler imported successfully")
                
                auth0_payload, supabase_token = auth0_jwt_handler.process_auth0_token(token_info['access_token'], user_info, role)
                print(f"DEBUG: JWT processing completed successfully")
                
                # Store both Auth0 and Supabase tokens
                session['auth0_user'] = user_info
                session['auth0_access_token'] = token_info['access_token']
                session['supabase_token'] = supabase_token
                
                print(f"DEBUG: Generated Supabase JWT for user: {user_info.get('email')}")
                print(f"DEBUG: Supabase token: {supabase_token[:50]}...")
                
            except Exception as e:
                print(f"DEBUG: Error generating Supabase JWT: {e}")
                import traceback
                traceback.print_exc()
                # Fallback: store only Auth0 info
                session['auth0_user'] = user_info
                session['auth0_access_token'] = token_info['access_token']
            
            return redirect(url_for('dashboard'))
            
        except requests.exceptions.RequestException as e:
            return f"Authentication failed: {str(e)}", 400
        except Exception as e:
            return f"Authentication failed: {str(e)}", 400
    
    def logout(self):
        """
        Logout from Auth0
        """
        # Clear session
        session.clear()
        
        # Redirect to Auth0 logout
        # Use explicit logout URL from environment variable or fallback to url_for
        from auth0_config import AUTH0_CALLBACK_URL
        if AUTH0_CALLBACK_URL:
            # Extract base URL from callback URL (remove /auth0/callback)
            base_url = AUTH0_CALLBACK_URL.replace('/auth0/callback', '')
            return_url = base_url + '/'
        else:
            return_url = url_for('index', _external=True)
        
        logout_url = f"{self.logout_url}?returnTo={return_url}&client_id={self.client_id}"
        return redirect(logout_url)
    
    def get_user_info(self):
        """
        Get current user information
        """
        return session.get('auth0_user')

def login_required_auth0(f):
    """
    Decorator to require an Auth0 login with an admin or staff role.
    Must go below @app.route, otherwise Flask registers the unprotected function.
    """
    from functools import wraps
    
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'auth0_user' not in session:
            return redirect(url_for('auth0_login'))
        if get_user_role(session['auth0_user']) is None:
            return (
                "Your account doesn't have access to this app. Ask an admin to "
                f"assign you a role, then <a href=\"{url_for('auth0_logout')}\">log out</a> "
                "and sign in again."
            ), 403
        return f(*args, **kwargs)
    
    return decorated_function

def get_current_user():
    """
    Get current user information
    """
    return session.get('auth0_user')
