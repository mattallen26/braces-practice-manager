# Auth0 + Supabase Integration Guide

## What This Does

This setup lets users log in with Auth0 (your user management system) and then access your Supabase database securely. Think of it like this:

- **Auth0** = The bouncer at a club (checks IDs and lets people in)
- **Supabase** = The club itself (where the data lives)
- **Flask** = The bridge between them (makes sure only verified people get database access)

## How It Works (Simple Version)

1. **User logs in** → Auth0 checks their credentials
2. **Auth0 says "OK"** → Sends back a token saying "this person is verified"
3. **Flask gets the token** → Verifies it's real and creates a database access token
4. **User accesses data** → Supabase sees the token and says "OK, you can see everything"

## Step 1: Set Up Supabase Security Rules

Run this in your Supabase SQL Editor:

```sql
-- Turn on security for all your tables
ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
ALTER TABLE treatments ENABLE ROW LEVEL SECURITY;
ALTER TABLE payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE general_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE settings ENABLE ROW LEVEL SECURITY;

-- Create rules that say "any verified user can access everything"
CREATE POLICY "Allow all authenticated users" ON patients
    FOR ALL USING (auth.role() = 'authenticated');

CREATE POLICY "Allow all authenticated users" ON appointments
    FOR ALL USING (auth.role() = 'authenticated');

CREATE POLICY "Allow all authenticated users" ON treatments
    FOR ALL USING (auth.role() = 'authenticated');

CREATE POLICY "Allow all authenticated users" ON payments
    FOR ALL USING (auth.role() = 'authenticated');

CREATE POLICY "Allow all authenticated users" ON general_notes
    FOR ALL USING (auth.role() = 'authenticated');

CREATE POLICY "Allow all authenticated users" ON settings
    FOR ALL USING (auth.role() = 'authenticated');
```

## Step 2: Get Your Keys

You need two important keys from Supabase:

1. **Service Role Key** - Go to Supabase Dashboard → Settings → API → Service Role Key
2. **JWT Secret** - Go to Supabase Dashboard → Settings → API → JWT Secret

## Step 3: Add Keys to Your .env File

```bash
# Your Supabase project info
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_KEY=your-anon-key-here
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key-here
SUPABASE_JWT_SECRET=your-jwt-secret-here

# Your Auth0 info
AUTH0_DOMAIN=your-domain.auth0.com
AUTH0_CLIENT_ID=your-client-id
AUTH0_CLIENT_SECRET=your-client-secret
AUTH0_CALLBACK_URL=http://localhost:5001/auth0/callback
AUTH0_AUDIENCE=https://your-domain.auth0.com/api/v2/
```

## Step 4: Install Required Packages

```bash
pip install PyJWT cryptography
```

## Step 5: How the Verification Process Works

### When Someone Logs In:

1. **User clicks "Login"** → Gets redirected to Auth0
2. **User enters credentials** → Auth0 checks if they're correct
3. **Auth0 creates a token** → Like a temporary ID card saying "this person is verified"
4. **User gets redirected back** → Flask receives the token
5. **Flask verifies the token** → Makes sure it's real and not fake
6. **Flask creates a database token** → A special token that Supabase understands
7. **Both tokens get stored** → In the user's session (like temporary memory)
8. **User can now access data** → All database requests use the special token

### What Each Token Does:

- **Auth0 Token**: Proves the user is who they say they are
- **Supabase Token**: Gives them permission to access the database
- **Session**: Remembers both tokens until the user logs out

## Step 6: Files That Were Created/Modified

### New Files:
- `auth0_jwt_handler.py` - Handles the token verification and creation
- `static/js/supabase-client.js` - Frontend code for database access

### Modified Files:
- `auth0_auth.py` - Added token creation after login
- `app.py` - Updated to use the new token system
- `templates/base.html` - Added the frontend code

## Step 7: Testing

1. **Start your app**: `source venv/bin/activate && python3 app.py`
2. **Log in**: Go to your app and click login
3. **Check the terminal**: You should see messages like:
   ```
   DEBUG: Using Supabase JWT for authenticated user: your-email@example.com
   DEBUG: Supabase query completed successfully
   ```
4. **Test pages**: Try the dashboard, patients, appointments - they should all work

## Step 8: Troubleshooting

### If you see "No Supabase token found":
- Check if you're actually logged in
- Make sure `SUPABASE_JWT_SECRET` is set correctly
- Look for errors in the Flask terminal

### If you see "PGRST301: No suitable key":
- Your JWT secret is wrong - double-check it in Supabase
- Make sure you copied the entire secret

### If you see "PGRST303: JWT issued at future":
- Restart your Flask app - this is usually a clock issue

### If data doesn't load:
- Check if your RLS policies are set up correctly
- Make sure your tables have data in them
- Look at the Flask terminal for error messages

## Why This Setup Works

- **Auth0 handles user management** - No need to build login systems
- **Supabase handles database security** - RLS policies protect your data
- **Flask bridges them together** - Creates the right tokens for each system
- **Users get seamless access** - Log in once, access everything they're allowed to see

## Security Notes

- Tokens expire after 1 hour for security
- Only verified users can access the database
- All access goes through security rules
- Keep your secrets secret (don't share them)

## What You Can Do Next

- Add more specific security rules if needed
- Monitor who's accessing what data
- Add user-specific data filtering
- Set up automatic token refresh if needed
