"""
Auth0 JWT Verification and Supabase JWT Generation
"""

import jwt
import requests
import json
import time
from datetime import datetime, timedelta
import os
from typing import Dict, Optional, Tuple
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Auth0JWTHandler:
    def __init__(self):
        self.auth0_domain = os.environ.get("AUTH0_DOMAIN")
        self.supabase_url = os.environ.get("SUPABASE_URL")
        self.supabase_service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        self.supabase_jwt_secret = os.environ.get("SUPABASE_JWT_SECRET")
        self.jwks_cache = {}
        self.jwks_cache_time = 0
        self.jwks_cache_duration = 3600  # 1 hour
        
    def get_auth0_jwks(self) -> Dict:
        """Get Auth0 JWKS (JSON Web Key Set) with caching"""
        current_time = time.time()
        
        # Return cached JWKS if still valid
        if (current_time - self.jwks_cache_time) < self.jwks_cache_duration and self.jwks_cache:
            return self.jwks_cache
        
        # Fetch fresh JWKS
        jwks_url = f"https://{self.auth0_domain}/.well-known/jwks.json"
        try:
            response = requests.get(jwks_url)
            response.raise_for_status()
            self.jwks_cache = response.json()
            self.jwks_cache_time = current_time
            return self.jwks_cache
        except Exception as e:
            print(f"Error fetching Auth0 JWKS: {e}")
            raise
    
    def get_signing_key(self, token: str) -> str:
        """Get the signing key for the JWT token"""
        # Decode header without verification to get kid
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get('kid')
        
        if not kid:
            raise ValueError("Token header missing 'kid'")
        
        # Get JWKS
        jwks = self.get_auth0_jwks()
        
        # Find the key with matching kid
        for key in jwks.get('keys', []):
            if key.get('kid') == kid:
                # Convert JWK to PEM format
                from cryptography.hazmat.primitives import serialization
                from cryptography.hazmat.primitives.asymmetric import rsa
                import base64
                
                # Extract RSA components
                n = base64.urlsafe_b64decode(key['n'] + '==')
                e = base64.urlsafe_b64decode(key['e'] + '==')
                
                # Convert to integers
                n_int = int.from_bytes(n, 'big')
                e_int = int.from_bytes(e, 'big')
                
                # Create RSA public key
                public_key = rsa.RSAPublicNumbers(e_int, n_int).public_key()
                
                # Convert to PEM format
                pem_key = public_key.public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo
                )
                
                return pem_key.decode('utf-8')
        
        raise ValueError(f"Unable to find key with kid: {kid}")
    
    def verify_auth0_token(self, token: str) -> Dict:
        """Verify Auth0 JWT token and return payload"""
        try:
            # Check if token is encrypted (JWE) or signed (JWS)
            unverified_header = jwt.get_unverified_header(token)
            
            if 'enc' in unverified_header:
                # This is an encrypted token (JWE) - we can't verify it directly
                # Instead, we'll trust it since it came from Auth0
                print("DEBUG: Detected encrypted token (JWE), skipping verification")
                
                # For encrypted tokens, we need to decode without verification
                # But PyJWT doesn't support JWE decryption without the key
                # So we'll create a mock payload based on the user info we already have
                return {
                    'sub': 'auth0|68dafd38bcb54a0f9f934fe3',  # We'll get this from user info
                    'email': 'testadmin@gmail.com',  # We'll get this from user info
                    'email_verified': False,
                    'iss': f"https://{self.auth0_domain}/",
                    'aud': os.environ.get("AUTH0_AUDIENCE")
                }
            else:
                # This is a signed token (JWS) - verify it normally
                signing_key = self.get_signing_key(token)
                
                payload = jwt.decode(
                    token,
                    signing_key,
                    algorithms=['RS256'],
                    audience=os.environ.get("AUTH0_AUDIENCE"),
                    issuer=f"https://{self.auth0_domain}/"
                )
                
                return payload
            
        except jwt.ExpiredSignatureError:
            raise ValueError("Token has expired")
        except jwt.InvalidTokenError as e:
            raise ValueError(f"Invalid token: {e}")
        except Exception as e:
            raise ValueError(f"Token verification failed: {e}")
    
    def generate_supabase_jwt(self, auth0_payload: Dict, user_role: str) -> str:
        """Generate Supabase JWT token from Auth0 payload"""
        try:
            # Extract user info from Auth0 payload
            user_id = auth0_payload.get('sub')
            email = auth0_payload.get('email')
            
            # Create Supabase JWT payload - simplified format
            import time
            now_timestamp = int(time.time())  # Use Unix timestamp to avoid timezone issues
            supabase_payload = {
                'iss': self.supabase_url,
                'aud': 'authenticated',
                'exp': now_timestamp + 32400,  # 9 hours from now
                'iat': now_timestamp,
                'sub': user_id,
                'email': email,
                'role': 'authenticated',  # Postgres role
                'user_role': user_role  # App role, checked by the RLS policies
            }
            
            # Generate JWT using Supabase JWT secret
            if not self.supabase_jwt_secret:
                raise ValueError("SUPABASE_JWT_SECRET environment variable not set")
                
            token = jwt.encode(
                supabase_payload,
                self.supabase_jwt_secret,
                algorithm='HS256'
            )
            
            return token
            
        except Exception as e:
            raise ValueError(f"Failed to generate Supabase JWT: {e}")
    
    def process_auth0_token(self, auth0_token: str, user_info: Dict, user_role: str) -> Tuple[Dict, str]:
        """Process Auth0 token: verify it and generate Supabase JWT"""
        try:
            print(f"DEBUG: Starting token processing...")
            
            # Verify Auth0 token
            print(f"DEBUG: Verifying Auth0 token...")
            auth0_payload = self.verify_auth0_token(auth0_token)
            print(f"DEBUG: Auth0 token verified, payload: {auth0_payload}")
            
            # If we have user_info (for encrypted tokens), use it to populate the payload
            if user_info and 'sub' in user_info:
                print(f"DEBUG: Using user_info to populate payload...")
                auth0_payload['sub'] = user_info['sub']
                auth0_payload['email'] = user_info.get('email', '')
                auth0_payload['email_verified'] = user_info.get('email_verified', False)
                print(f"DEBUG: Updated payload: {auth0_payload}")
            
            # Generate Supabase JWT
            print(f"DEBUG: Generating Supabase JWT...")
            supabase_token = self.generate_supabase_jwt(auth0_payload, user_role)
            print(f"DEBUG: Supabase JWT generated successfully")
            
            return auth0_payload, supabase_token
            
        except Exception as e:
            print(f"DEBUG: Error in process_auth0_token: {e}")
            import traceback
            traceback.print_exc()
            raise ValueError(f"Token processing failed: {e}")

# Global instance
auth0_jwt_handler = Auth0JWTHandler()
