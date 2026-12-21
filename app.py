from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_cors import CORS
from supabase import create_client, Client
# Removed old auth import
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
import os
import uuid
import json
import ast
import re
from dotenv import load_dotenv
from sendgrid import SendGridAPIClient
import stripe
from sendgrid.helpers.mail import Mail
# Auth0 imports
from auth0_config import init_auth0
from auth0_auth import Auth0Auth, login_required_auth0, get_current_user

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")

# Enable CORS for all domains on all routes
CORS(app, origins=["https://www.bracesoncollegeorthodontics.com", "https://bracesoncollegeorthodontics.com"])

# Stripe configuration
stripe.api_key = os.environ.get("STRIPE_SECRET_KEY")
# Initialize Auth0
auth0_client = init_auth0(app)
auth0_auth = Auth0Auth(auth0_client)

# Custom Jinja2 filters for time formatting
def format_time_12h(value):
    """Convert time to 12-hour format"""
    from datetime import time as Time, datetime as DateTime
    
    if isinstance(value, str):
        try:
            # Try parsing as ISO datetime
            dt = DateTime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%I:%M %p')
        except:
            try:
                # Try parsing as time only (HH:MM:SS)
                time_obj = Time.fromisoformat(value)
                return time_obj.strftime('%I:%M %p')
            except:
                return value
    elif isinstance(value, Time):
        # Handle datetime.time objects
        return value.strftime('%I:%M %p')
    elif hasattr(value, 'strftime'):
        # Handle datetime.datetime objects
        return value.strftime('%I:%M %p')
    return value

def format_datetime_12h(value):
    """Convert datetime to 12-hour format"""
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%B %d, %Y at %I:%M %p')
        except:
            return value
    elif hasattr(value, 'strftime'):
        return value.strftime('%B %d, %Y at %I:%M %p')
    return value

def format_date(value):
    """Format date nicely"""
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%B %d, %Y')
        except:
            return value
    elif hasattr(value, 'strftime'):
        return value.strftime('%B %d, %Y')
    return value

# Register filters
app.jinja_env.filters['time'] = format_time_12h
app.jinja_env.filters['datetime'] = format_datetime_12h
app.jinja_env.filters['date'] = format_date

# Supabase configuration
supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_KEY")

# SendGrid configuration
sendgrid_api_key = os.environ.get("SENDGRID_API_KEY")
from_email = os.environ.get("FROM_EMAIL")

# Initialize Supabase client lazily
supabase: Client = None

def get_supabase():
    global supabase
    
    # Check if we have a Supabase JWT token in session
    supabase_token = session.get('supabase_token')
    
    if supabase_token:
        # Use the Supabase JWT token for authenticated requests
        if supabase is None:
            supabase = create_client(supabase_url, supabase_key)
        
        # Set the Authorization header with the Supabase JWT
        supabase.postgrest.session.headers.update({
            'Authorization': f'Bearer {supabase_token}'
        })
        
        auth0_user = session.get('auth0_user')
        print(f"DEBUG: Using Supabase JWT for authenticated user: {auth0_user.get('email') if auth0_user else 'unknown'}")
        
    else:
        # Fallback to service role key (for admin operations)
        if supabase is None:
            supabase = create_client(supabase_url, supabase_key)
        
        print(f"DEBUG: Using service role key (no Supabase JWT found)")
    
    return supabase

# Helper functions
def get_current_user():
    """Get current logged in user from Auth0 session"""
    auth0_user = session.get("auth0_user")
    if not auth0_user:
        return None
    
    # Add compatibility fields for the existing code
    # Auth0 users have 'sub' field as their unique identifier
    auth0_user['id'] = auth0_user.get('sub')
    
    # Debug: Print full Auth0 user structure
    print(f"DEBUG: Full Auth0 user data: {auth0_user}")
    
    # Extract role from Auth0 user metadata or app_metadata
    # Auth0 roles can be stored in multiple places
    roles = []
    
    # Check auth0_roles from Management API first
    if 'auth0_roles' in auth0_user and auth0_user['auth0_roles']:
        roles = auth0_user['auth0_roles']
    # Check app_metadata.roles
    elif 'app_metadata' in auth0_user and 'roles' in auth0_user['app_metadata']:
        roles = auth0_user['app_metadata']['roles']
    # Check user_metadata.roles  
    elif 'user_metadata' in auth0_user and 'roles' in auth0_user['user_metadata']:
        roles = auth0_user['user_metadata']['roles']
    # Check app_metadata.authorization.roles
    elif 'app_metadata' in auth0_user and 'authorization' in auth0_user['app_metadata'] and 'roles' in auth0_user['app_metadata']['authorization']:
        roles = auth0_user['app_metadata']['authorization']['roles']
    # Check for custom role claim (https://your-domain/roles)
    elif f'https://{os.environ.get("AUTH0_DOMAIN")}/roles' in auth0_user:
        roles = auth0_user[f'https://{os.environ.get("AUTH0_DOMAIN")}/roles']
    # Check for direct roles property
    elif 'roles' in auth0_user:
        roles = auth0_user['roles']
    
    print(f"DEBUG: Found roles: {roles}")
    
    # Set role - default to 'staff' if no roles found
    if roles:
        role = roles[0].lower()  # Use first role, convert to lowercase
        print(f"DEBUG: Set role to: {role}")
    else:
        role = 'staff'  # Default role
        print(f"DEBUG: No roles found, defaulting to: {role}")
    
    # Return simplified user object
    return {
        'id': auth0_user.get('sub'),
        'email': auth0_user.get('email'),
        'name': auth0_user.get('name'),
        'role': role,
        'email_verified': auth0_user.get('email_verified', False)
    }

def get_auth0_staff():
    """Get staff users from Auth0 using Management API with session caching"""
    try:
        import requests
        from auth0_config import AUTH0_DOMAIN, AUTH0_CLIENT_ID, AUTH0_CLIENT_SECRET
        
        # Check if Auth0 credentials are properly configured
        if not AUTH0_DOMAIN or AUTH0_DOMAIN == 'your-domain.auth0.com':
            print("DEBUG: Auth0 credentials not configured, returning fallback staff list")
            # Return fallback staff for testing
            return [
                {'id': 'auth0|test1', 'first_name': 'Dr. Smith', 'last_name': 'Johnson', 'email': 'dr.smith@example.com', 'role': 'staff'},
                {'id': 'auth0|test2', 'first_name': 'Jane', 'last_name': 'Doe', 'email': 'jane@example.com', 'role': 'staff'},
                {'id': 'auth0|test3', 'first_name': 'Mike', 'last_name': 'Wilson', 'email': 'mike@example.com', 'role': 'staff'}
            ]
        
        # PERFORMANCE OPTIMIZATION: Check session cache first
        if 'cached_staff_list' in session:
            cache_time = session.get('staff_cache_time', 0)
            current_time = datetime.now().timestamp()
            # Cache for 10 minutes (600 seconds)
            if current_time - cache_time < 600:
                print("DEBUG: Using cached staff data")
                return session['cached_staff_list']
        
        # Get Management API token using the correct approach
        domain = AUTH0_DOMAIN
        client_id = AUTH0_CLIENT_ID
        client_secret = AUTH0_CLIENT_SECRET
        audience = f'https://{domain}/api/v2/'
        
        token_url = f'https://{domain}/oauth/token'
        token_data = {
            'grant_type': 'client_credentials',
            'client_id': client_id,
            'client_secret': client_secret,
            'audience': audience
        }
        
        print(f"DEBUG: Getting Management API token from {token_url}")
        response = requests.post(token_url, json=token_data)
        
        if response.status_code != 200:
            print(f"DEBUG: Token request failed: {response.status_code} - {response.text}")
            return []
        
        token_response = response.json()
        access_token = token_response['access_token']
        print(f"DEBUG: Got Management API token successfully")
        
        # Get all users
        users_url = f'https://{domain}/api/v2/users'
        headers = {'Authorization': f'Bearer {access_token}'}
        
        users_response = requests.get(users_url, headers=headers)
        
        if users_response.status_code != 200:
            print(f"DEBUG: Users request failed: {users_response.status_code} - {users_response.text}")
            return []
        
        users = users_response.json()
        print(f"DEBUG: Found {len(users)} total users")
        
        # Filter users with Staff role using Management API roles endpoint
        staff_users = []
        for user in users:
            user_id = user.get('user_id')
            if not user_id:
                continue
                
            # Get user roles from Management API
            user_roles_url = f'https://{domain}/api/v2/users/{user_id}/roles'
            user_roles_response = requests.get(user_roles_url, headers=headers)
            
            if user_roles_response.status_code == 200:
                user_roles_data = user_roles_response.json()
                user_roles = [role['name'] for role in user_roles_data]
                print(f"DEBUG: User {user.get('email', 'No email')} has roles: {user_roles}")
                
                if 'Staff' in user_roles or 'staff' in user_roles or 'STAFF' in user_roles:
                    # Parse name
                    name_parts = user.get('name', '').split()
                    if not name_parts and user.get('email'):
                        email_name = user.get('email', '').split('@')[0]
                        name_parts = [email_name]
                    
                    first_name = name_parts[0] if name_parts else 'User'
                    last_name = name_parts[-1] if len(name_parts) > 1 else ''
                    
                    staff_users.append({
                        'id': user.get('user_id'),
                        'first_name': first_name,
                        'last_name': last_name,
                        'email': user.get('email'),
                        'role': 'staff'
                    })
            else:
                print(f"DEBUG: Could not fetch roles for {user.get('email', 'No email')}: {user_roles_response.status_code}")
        
        print(f"DEBUG: Found {len(staff_users)} staff users via Management API")
        
        # PERFORMANCE OPTIMIZATION: Cache the results in session
        session['cached_staff_list'] = staff_users
        session['staff_cache_time'] = datetime.now().timestamp()
        print("DEBUG: Cached staff data in session")
        
        return staff_users
        
    except Exception as e:
        print(f"DEBUG: Error getting Auth0 staff via Management API: {e}")
        return []    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'auth0_user' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator to require admin access"""
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        # For Auth0 users, check if they have admin role in their metadata
        if not user or user.get("role") != "admin":
            flash("Admin access required.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated_function


def create_patient_folder_name(first_name, last_name, date_of_birth):
    """Create a folder name for patient images"""
    # Clean names (remove special characters, spaces become underscores)
    clean_first = re.sub(r'[^a-zA-Z0-9]', '_', first_name.lower())
    clean_last = re.sub(r'[^a-zA-Z0-9]', '_', last_name.lower())
    
    # Format date of birth (YYYY-MM-DD)
    if date_of_birth:
        dob_str = date_of_birth.replace('-', '')
    else:
        dob_str = 'unknown'
    
    return f"{clean_first}_{clean_last}_{dob_str}"

def get_image_descriptions(patient_id):
    """Get image descriptions for a patient"""
    try:
        patient_response = get_supabase().table('patients').select('first_name, last_name, date_of_birth').eq('id', patient_id).single().execute()
        if not patient_response.data:
            return {}
        
        patient = patient_response.data
        folder_name = create_patient_folder_name(patient['first_name'], patient['last_name'], patient['date_of_birth'])
        
        # Try to get descriptions file from storage
        try:
            descriptions_response = get_supabase().storage.from_("patient-images").download(f"{folder_name}/descriptions.json")
            if descriptions_response:
                return json.loads(descriptions_response.decode('utf-8'))
        except:
            pass  # File doesn't exist yet
        
        return {}
    except Exception as e:
        print(f"DEBUG: Error getting image descriptions: {str(e)}")
        return {}

def save_image_descriptions(patient_id, descriptions):
    """Save image descriptions for a patient"""
    try:
        patient_response = get_supabase().table('patients').select('first_name, last_name, date_of_birth').eq('id', patient_id).single().execute()
        if not patient_response.data:
            return False
        
        patient = patient_response.data
        folder_name = create_patient_folder_name(patient['first_name'], patient['last_name'], patient['date_of_birth'])
        
        # Save descriptions to JSON file in patient folder
        descriptions_json = json.dumps(descriptions, indent=2)
        get_supabase().storage.from_("patient-images").upload(
            f"{folder_name}/descriptions.json",
            descriptions_json.encode('utf-8'),
            file_options={"content-type": "application/json"}
        )
        
        return True
    except Exception as e:
        print(f"DEBUG: Error saving image descriptions: {str(e)}")
        return False



# Routes
@app.route('/')
def index():
    if 'auth0_user' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

# Patient Onboarding Routes (Authentication required)
@app.route('/onboarding', methods=['GET', 'POST'])
@login_required_auth0
def patient_onboarding():
    if request.method == 'POST':
        try:
            # Get form data - only fields that exist in the Supabase patients table
            patient_data = {
                'first_name': request.form.get('first_name'),
                'last_name': request.form.get('last_name'),
                'email': request.form.get('email'),
                'phone': request.form.get('phone'),
                'date_of_birth': request.form.get('date_of_birth') if request.form.get('date_of_birth') else None,
                'address': request.form.get('address'),
                'postal_code': request.form.get('postal_code'),
                'insurance_provider': request.form.get('insurance_provider'),
                'policy_number': request.form.get('policy_number'),
                'referred_by': request.form.get('referred_by'),
                'dentist': request.form.get('dentist'),
                'physician': request.form.get('physician'),
                'status': 'active',  # Set default status
                # Medical History fields
                'bleeding_disorders': request.form.get('bleeding_disorders') == 'true' if request.form.get('bleeding_disorders') else None,
                'hepatitis': request.form.get('hepatitis') == 'true' if request.form.get('hepatitis') else None,
                'diabetes': request.form.get('diabetes') == 'true' if request.form.get('diabetes') else None,
                'epilepsy': request.form.get('epilepsy') == 'true' if request.form.get('epilepsy') else None,
                'headaches': request.form.get('headaches') == 'true' if request.form.get('headaches') else None,
                'rheumatic_fever': request.form.get('rheumatic_fever') == 'true' if request.form.get('rheumatic_fever') else None,
                'medications': request.form.get('medications'),
                'communicable_infection_or_disease': request.form.get('communicable_infection_or_disease'),
                'heart_abnormalities': request.form.get('heart_abnormalities'),
                'extra_medical_information': request.form.get('extra_medical_information'),
                # Consent form
                'consent_agreed': request.form.get('consent_checkbox') == 'on',
                # Dental History fields
                'reason_for_coming': request.form.get('reason_for_coming'),
                'prior_treatment': request.form.get('prior_treatment'),
                'grind_teeth': request.form.get('grind_teeth') == 'true' if request.form.get('grind_teeth') else None,
                'difficulty_opening_mouth': request.form.get('difficulty_opening_mouth') == 'true' if request.form.get('difficulty_opening_mouth') else None,
                'noises_from_jaw_joints': request.form.get('noises_from_jaw_joints') == 'true' if request.form.get('noises_from_jaw_joints') else None,
                'ear_or_cheek_pain': request.form.get('ear_or_cheek_pain') == 'true' if request.form.get('ear_or_cheek_pain') else None,
                'pain_chewing_or_yawning': request.form.get('pain_chewing_or_yawning') == 'true' if request.form.get('pain_chewing_or_yawning') else None,
                'uncomfortable_or_unusual_bite': request.form.get('uncomfortable_or_unusual_bite') == 'true' if request.form.get('uncomfortable_or_unusual_bite') else None,
                'injury_to_jaw_head_or_neck': request.form.get('injury_to_jaw_head_or_neck') == 'true' if request.form.get('injury_to_jaw_head_or_neck') else None,
                'arthritis': request.form.get('arthritis') == 'true' if request.form.get('arthritis') else None,
                'temporomandibular_disorder': request.form.get('temporomandibular_disorder') == 'true' if request.form.get('temporomandibular_disorder') else None,
                'thumb_sucking': request.form.get('thumb_sucking') == 'true' if request.form.get('thumb_sucking') else None,
                'lip_biting_or_sucking': request.form.get('lip_biting_or_sucking') == 'true' if request.form.get('lip_biting_or_sucking') else None,
                'tonsils_and_adenoids_removed': request.form.get('tonsils_and_adenoids_removed') == 'true' if request.form.get('tonsils_and_adenoids_removed') else None,
                'trouble_breathing_through_nose': request.form.get('trouble_breathing_through_nose') == 'true' if request.form.get('trouble_breathing_through_nose') else None,
                'puberty': request.form.get('puberty') == 'true' if request.form.get('puberty') else None
            }
            
            # Set patient type based on form selection
            patient_type = request.form.get('patient_type', 'adult')
            print(f"DEBUG: Received patient_type: {patient_type}")
            print(f"DEBUG: All form data: {dict(request.form)}")
            if patient_type == 'child':
                patient_data['patient_child'] = True
                patient_data['patient_adult'] = False
                # Add child-specific fields
                grade_value = request.form.get('grade')
                patient_data.update({
                    'school': request.form.get('school'),
                    'grade': int(grade_value) if grade_value and grade_value.isdigit() else None,
                    'sports_or_hobbies': request.form.get('sports_or_hobbies'),
                    'person_responsible': request.form.get('person_responsible'),
                    'person_responsible_relationship': request.form.get('person_responsible_relationship'),
                    'person_responsible_workplace': request.form.get('person_responsible_workplace')
                })
            else:
                patient_data['patient_child'] = False
                patient_data['patient_adult'] = True
                # Add adult-specific fields
                patient_data.update({
                    'workplace': request.form.get('workplace'),
                    'occupation': request.form.get('occupation'),
                    'marital_status': request.form.get('marital_status')
                })
            
            # Remove any None values
            patient_data = {k: v for k, v in patient_data.items() if v is not None and v != ''}
            
            # Insert patient data
            response = get_supabase().table('patients').insert(patient_data).execute()
            
            if response.data:
                # Redirect to success page with reload capability
                return redirect(url_for('onboarding_success'))
            else:
                flash('Error submitting your information. Please try again.', 'error')
        except Exception as e:
            print(f"DEBUG: Error in patient onboarding: {e}")
            
            # Parse the error to provide user-friendly messages
            error_message = "There was an issue with your form submission. "
            
            if hasattr(e, 'args') and len(e.args) > 0:
                error_str = str(e.args[0])
                
                # Database constraint errors
                if 'invalid input syntax for type smallint' in error_str:
                    error_message += "Please select a valid grade level from the dropdown menu."
                elif 'duplicate key value violates unique constraint' in error_str:
                    error_message += "A patient with this email address already exists. Please use a different email or contact us if you believe this is an error."
                elif 'value too long' in error_str:
                    error_message += "One or more fields contain too much text. Please shorten your entries and try again."
                elif 'not-null constraint' in error_str:
                    error_message += "Please fill in all required fields (marked with *) and try again."
                elif 'foreign key constraint' in error_str:
                    error_message += "There was an issue with the data relationships. Please check your entries and try again."
                else:
                    error_message += "Please check all your entries and try again. If the problem persists, please contact us for assistance."
            else:
                error_message += "Please check all your entries and try again. If the problem persists, please contact us for assistance."
            
            flash(error_message, 'error')
    
    # GET request - show onboarding form
    return render_template('onboarding.html', patient_type='adult')

@app.route('/onboarding/success')
def onboarding_success():
    return render_template('onboarding_success.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    # Redirect to Auth0 login
    return redirect(url_for('auth0_login'))

@app.route('/logout')
def logout():
    return redirect(url_for('auth0_logout'))

@app.route('/dashboard')
@login_required_auth0
def dashboard():
    try:
        print(f"DEBUG: Dashboard route executing...")
        current_user = get_current_user()
        print(f"DEBUG: Current user: {current_user}")
        
        print(f"DEBUG: About to execute Supabase query...")
        # Get stats - check all patients first
        try:
            all_patients_response = get_supabase().table('patients').select('id, status', count='exact').execute()
            print(f"DEBUG: Supabase query completed successfully")
        except Exception as e:
            print(f"DEBUG: Supabase query failed: {e}")
            import traceback
            traceback.print_exc()
            raise
        print(f"DEBUG: All patients query response: {all_patients_response}")
        print(f"DEBUG: All patients count: {all_patients_response.count}")
        
        # Check what statuses exist
        if all_patients_response.data:
            statuses = [p.get('status') for p in all_patients_response.data]
            print(f"DEBUG: Patient statuses found: {set(statuses)}")
        
        patients_response = get_supabase().table('patients').select('id', count='exact').eq('status', 'active').execute()
        print(f"DEBUG: Active patients query response: {patients_response}")
        print(f"DEBUG: Active patients count: {patients_response.count}")
        total_patients = patients_response.count if patients_response.count else 0
        
        # Check all appointments first
        all_appointments_response = get_supabase().table('appointments').select('id, status, appointment_date', count='exact').execute()
        print(f"DEBUG: All appointments query response: {all_appointments_response}")
        print(f"DEBUG: All appointments count: {all_appointments_response.count}")
        
        # Check what statuses exist
        if all_appointments_response.data:
            statuses = [a.get('status') for a in all_appointments_response.data]
            print(f"DEBUG: Appointment statuses found: {set(statuses)}")
            dates = [a.get('appointment_date') for a in all_appointments_response.data[:3]]  # Show first 3 dates
            print(f"DEBUG: Sample appointment dates: {dates}")
        
        appointments_response = get_supabase().table('appointments').select('id', count='exact').eq('status', 'scheduled').gte('appointment_date', datetime.now().isoformat()).execute()
        print(f"DEBUG: Scheduled future appointments query response: {appointments_response}")
        print(f"DEBUG: Scheduled future appointments count: {appointments_response.count}")
        upcoming_appointments = appointments_response.count if appointments_response.count else 0
        
        # Get today's appointments count and list
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = datetime.now().replace(hour=23, minute=59, second=59, microsecond=999999)
        
        todays_appointments_response = get_supabase().table('appointments').select('id', count='exact').gte('appointment_date', today_start.isoformat()).lte('appointment_date', today_end.isoformat()).execute()
        todays_appointments = todays_appointments_response.count if todays_appointments_response.count else 0
        
        # Get today's appointments list
        todays_appointment_list = get_supabase().table('appointments').select('*, patients(first_name, last_name)').gte('appointment_date', today_start.isoformat()).lte('appointment_date', today_end.isoformat()).order('appointment_date').execute()
        # Enhance today's appointments with staff name information
        staff_list = get_auth0_staff()
        staff_dict = {staff["id"]: {"name": f"{staff["first_name"]} {staff["last_name"]}".strip(), "email": staff["email"]} for staff in staff_list}
        
        for appointment in todays_appointment_list.data:
            if appointment.get("user_id") and appointment["user_id"] in staff_dict:
                appointment["staff_name"] = staff_dict[appointment["user_id"]]["name"] if staff_dict[appointment["user_id"]]["name"] else staff_dict[appointment["user_id"]]["email"]
            else:
                appointment["staff_name"] = None        
        return render_template('dashboard.html',
                             total_patients=total_patients,
                             upcoming_appointments=upcoming_appointments,
                             todays_appointments=todays_appointments,
                             todays_appointment_list=todays_appointment_list.data,
                             current_user=current_user)
    except Exception as e:
        flash('Error loading dashboard data.', 'error')
        current_user = get_current_user()
        return render_template('dashboard.html', total_patients=0, upcoming_appointments=0, todays_appointments=0, todays_appointment_list=[], current_user=current_user)

@login_required_auth0
@app.route('/calendar')
def calendar():
    # Get week offset from query parameters
    week_offset = request.args.get('week_offset', 0, type=int)
    try:
        current_user = get_current_user()
        
        # Calculate week dates (weekdays only)
        today = datetime.now().date()
        week_start = today - timedelta(days=today.weekday()) + timedelta(weeks=week_offset)
        week_end = week_start + timedelta(days=4)  # Friday (4 days after Monday)
        week_start_str = week_start.isoformat()
        week_end_str = week_end.isoformat() + 'T23:59:59'  # Include full day for Friday
        
        # Get appointments for the week with patient and staff information
        appointments_query = get_supabase().table('appointments').select('*, patients(id, first_name, last_name)')
        
        if current_user.get('role') == 'admin':
            # Admin sees all appointments
            weekly_appointments_response = appointments_query.gte('appointment_date', week_start_str).lte('appointment_date', week_end_str).order('appointment_date').execute()
        else:
            # Staff sees all appointments (since we are using Auth0 roles, not database staff mapping)
            weekly_appointments_response = appointments_query.gte('appointment_date', week_start_str).lte('appointment_date', week_end_str).order('appointment_date').execute()
        
        weekly_appointments = weekly_appointments_response.data if weekly_appointments_response.data else []
        
        # Process appointments for weekly view and create week structure
        schedule_data = []
        week_days = []
        
        # Create week structure with dates
        for i in range(5):  # Only weekdays (Monday-Friday)
            day_date = week_start + timedelta(days=i)
            week_days.append({
                'date': day_date,
                'name': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'][i],
                'date_str': day_date.strftime('%m/%d')
            })
        
        # Get Auth0 staff for color coding
        auth0_staff = get_auth0_staff()
        
        # Assign colors to staff
        colors = ['#007bff', '#28a745', '#dc3545', '#ffc107', '#6f42c1', '#fd7e14', '#20c997']
        for i, staff in enumerate(auth0_staff):
            staff['color'] = colors[i % len(colors)]
        
        # Create staff lookup dictionary
        staff_dict = {staff['id']: staff for staff in auth0_staff}
        
        # Process appointments for calendar display
        appointment_groups = {}  # Group appointments by time slot
        
        for appointment in weekly_appointments:
            if appointment.get('user_id'):
                # Find staff color from Auth0 staff
                staff_color = '#cccccc'  # default color
                if appointment['user_id'] in staff_dict:
                    staff_color = staff_dict[appointment['user_id']]['color']
                
                appointment_date = datetime.fromisoformat(appointment['appointment_date'].replace('Z', '+00:00'))
                # Round down to the nearest 15-minute interval for grid placement
                minute_slot = (appointment_date.minute // 15) * 15
                exact_minute = appointment_date.minute  # Keep exact minute for CSS positioning
                
                # Create a unique key for this time slot
                time_slot_key = f"{appointment_date.date().isoformat()}_{appointment_date.hour}_{minute_slot}"
                
                if time_slot_key not in appointment_groups:
                    appointment_groups[time_slot_key] = []
                
                appointment_groups[time_slot_key].append({
                    'id': appointment['id'],
                    'title': f"{appointment['patients']['first_name']} {appointment['patients']['last_name']}",
                    'staff_name': staff_dict[appointment['user_id']]['email'] if appointment['user_id'] in staff_dict else 'Unknown',
                    'staff_id': appointment['user_id'],
                    'type': appointment['appointment_type'],
                    'date': appointment_date.date(),
                    'date_str': appointment_date.date().isoformat(),
                    'time': appointment_date.time(),
                    'hour': appointment_date.hour,
                    'minute': minute_slot,  # Use slot for grid placement
                    'exact_minute': exact_minute,  # Use exact minute for CSS positioning
                    'duration': appointment['duration_minutes'],
                    'status': appointment['status'],
                    'color': staff_color
                })
        
        # Flatten the grouped appointments for the template
        for time_slot_key, appointments in appointment_groups.items():
            for i, appointment in enumerate(appointments):
                appointment['slot_index'] = i  # Add index for CSS positioning
                appointment['total_in_slot'] = len(appointments)  # Add total count
                schedule_data.append(appointment)
        
        return render_template('calendar.html',
                             schedule_data=schedule_data,
                             auth0_staff=auth0_staff,
                             week_days=week_days,
                             week_start=week_start,
                             week_end=week_end,
                             current_user=current_user,
                             current_week_offset=week_offset)
    except Exception as e:
        print(f"Calendar error: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f"Error loading calendar data: {str(e)}", "error")
        today = datetime.now().date()
        return render_template("calendar.html", schedule_data=[], all_staff=[], week_days=[], week_start=today, week_end=today, current_week_offset=0)
    except Exception as e:
        print(f"Calendar error: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f"Error loading calendar data: {str(e)}", "error")
        today = datetime.now().date()
        return render_template("calendar.html", schedule_data=[], all_staff=[], week_days=[], week_start=today, week_end=today, current_week_offset=0)
    except Exception as e:
        print(f"Calendar error: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f"Error loading calendar data: {str(e)}", "error")
        today = datetime.now().date()
        return render_template("calendar.html", schedule_data=[], all_staff=[], week_days=[], week_start=today, week_end=today, current_week_offset=0)
    except Exception as e:
        print(f"Calendar error: {str(e)}")
        import traceback
        traceback.print_exc()
        flash(f"Error loading calendar data: {str(e)}", "error")
        today = datetime.now().date()
        return render_template("calendar.html", schedule_data=[], all_staff=[], week_days=[], week_start=today, week_end=today, current_week_offset=0)

@login_required_auth0
@app.route('/patients')
@login_required_auth0
def patients():
    try:
        current_user = get_current_user()
        response = get_supabase().table('patients').select('*').order('last_name').execute()
        return render_template('patients.html', patients=response.data, current_user=current_user)
    except Exception as e:
        flash('Error loading patients.', 'error')
        current_user = get_current_user()
        return render_template('patients.html', patients=[], current_user=current_user)

@login_required_auth0
@app.route('/patients/new', methods=['GET', 'POST'])
@login_required_auth0
def new_patient():
    if request.method == 'POST':
        try:
            patient_data = {
                'first_name': request.form.get('first_name'),
                'last_name': request.form.get('last_name'),
                'email': request.form.get('email'),
                'phone': request.form.get('phone'),
                'date_of_birth': request.form.get('date_of_birth') if request.form.get('date_of_birth') else None,
                'address': request.form.get('address'),
                'insurance_provider': request.form.get('insurance_provider'),
                'medical_history': request.form.get('medical_history'),
                'allergies': request.form.get('allergies')
            }
            
            response = get_supabase().table('patients').insert(patient_data).execute()
            
            if response.data:
                # Create patient folder in storage
                try:
                    patient = response.data[0]
                    folder_name = create_patient_folder_name(
                        patient['first_name'], 
                        patient['last_name'], 
                        patient['date_of_birth']
                    )
                    
                    # Create folder by uploading a placeholder file (Supabase doesn't have direct folder creation)
                    # We'll create a .gitkeep file to establish the folder structure
                    placeholder_content = b"# Patient folder created automatically"
                    get_supabase().storage.from_("patient-images").upload(
                        f"{folder_name}/.gitkeep",
                        placeholder_content,
                        file_options={"content-type": "text/plain"}
                    )
                    
                    print(f"DEBUG: Created patient folder: {folder_name}")
                except Exception as folder_error:
                    print(f"DEBUG: Error creating patient folder: {str(folder_error)}")
                    # Don't fail patient creation if folder creation fails
                
                flash('Patient added successfully!', 'success')
                return redirect(url_for('patients'))
            else:
                flash('Error adding patient.', 'error')
        except Exception as e:
            flash('Error adding patient.', 'error')
    
    return render_template('patient_form.html')

@login_required_auth0
@app.route('/patients/<int:patient_id>')
@login_required_auth0
def patient_detail(patient_id):
    try:
        # Get patient details
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        
        if not patient_response.data:
            flash('Patient not found.', 'error')
            return redirect(url_for('patients'))
            
        patient = patient_response.data
        
        # Get patient's appointments
        appointments_response = get_supabase().table('appointments').select('*').eq('patient_id', patient_id).order('appointment_date', desc=True).execute()
        appointments = appointments_response.data
        
        # Get patient's treatments
        treatments_response = get_supabase().table('treatments').select('*').eq('patient_id', patient_id).order('date_created', desc=True).execute()
        treatments = treatments_response.data
        
        # Get patient's payments
        payments_response = get_supabase().table('payments').select('*, treatments(treatment_name)').eq('patient_id', patient_id).order('payment_date', desc=True).execute()
        payments = payments_response.data
        
        # Get patient's general notes
        general_notes_response = get_supabase().table('general_notes').select('*').eq('patient_id', patient_id).order('created_date', desc=True).execute()
        general_notes = general_notes_response.data
        
        # Get patient's assessment
        assessment_response = get_supabase().table('assessment').select('*').eq('patient_id', patient_id).execute()
        assessment = assessment_response.data[0] if assessment_response.data else None
        
        # Calculate financial summary
        total_treatment_cost = sum(float(treatment.get('total_cost', 0)) for treatment in treatments)
        total_payments = sum(float(payment.get('amount', 0)) for payment in payments)
        balance_due = total_treatment_cost - total_payments
        
        # Get the tab parameter to determine which tab should be active
        active_tab = request.args.get('tab', 'background')
        
        return render_template('patient_detail.html', 
                             patient=patient, 
                             appointments=appointments,
                             treatments=treatments,
                             payments=payments,
                             general_notes=general_notes,
                             assessment=assessment,
                             active_tab=active_tab,
                             total_treatment_cost=total_treatment_cost,
                             total_payments=total_payments,
                             balance_due=balance_due)
    except Exception as e:
        flash('Error loading patient details.', 'error')
        return redirect(url_for('patients'))

@login_required_auth0
@app.route('/patients/<int:patient_id>/notes', methods=['POST'])
def add_general_note(patient_id):
    try:
        note_text = request.form.get('note_text')
        if not note_text or not note_text.strip():
            flash('Note text is required.', 'error')
            return redirect(url_for('patient_detail', patient_id=patient_id))
        
        # Get current user info
        current_user = get_current_user()
        print(f"DEBUG: Current user in add_general_note: {current_user}")
        print(f"DEBUG: Current user type: {type(current_user)}")
        print(f"DEBUG: Session data: {dict(session)}")
        
        user_id = current_user.get('sub') if current_user and isinstance(current_user, dict) else None
        print(f"DEBUG: User ID extracted: {user_id}")
        
        # Check Auth0 session specifically
        auth0_user = session.get('auth0_user')
        print(f"DEBUG: Auth0 user from session: {auth0_user}")
        print(f"DEBUG: Auth0 user type: {type(auth0_user)}")
        
        note_data = {
            'patient_id': patient_id,
            'note_text': note_text.strip(),
            'created_by': user_id
        }
        
        print(f"DEBUG: Note data being inserted: {note_data}")
        response = get_supabase().table('general_notes').insert(note_data).execute()
        print(f"DEBUG: Supabase response: {response}")
        
        if response.data:
            flash('General note added successfully!', 'success')
        else:
            flash('Error adding general note.', 'error')
            
    except Exception as e:
        print(f"DEBUG: Error adding general note: {e}")
        flash('Error adding general note.', 'error')
    
    return redirect(url_for('patient_detail', patient_id=patient_id))

@login_required_auth0
@app.route('/patients/<int:patient_id>/notes/<int:note_id>/edit', methods=['GET', 'POST'])
def edit_general_note(patient_id, note_id):
    if request.method == 'POST':
        try:
            note_text = request.form.get('note_text')
            if not note_text or not note_text.strip():
                flash('Note text is required.', 'error')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            
            # Update the note
            response = get_supabase().table('general_notes').update({
                'note_text': note_text.strip()
            }).eq('id', note_id).eq('patient_id', patient_id).execute()
            
            if response.data:
                flash('General note updated successfully!', 'success')
            else:
                flash('Error updating general note.', 'error')
                
        except Exception as e:
            print(f"DEBUG: Error updating general note: {e}")
            flash('Error updating general note.', 'error')
        
        return redirect(url_for('patient_detail', patient_id=patient_id))
    
    # GET request - show edit form
    try:
        # Get the note
        note_response = get_supabase().table('general_notes').select('*').eq('id', note_id).eq('patient_id', patient_id).single().execute()
        
        if not note_response.data:
            flash('Note not found.', 'error')
            return redirect(url_for('patient_detail', patient_id=patient_id))
        
        note = note_response.data
        
        # Get patient info for context
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        
        return render_template('general_note_edit.html', patient=patient, note=note)
        
    except Exception as e:
        flash('Error loading note.', 'error')
        return redirect(url_for('patient_detail', patient_id=patient_id))

# ======================
# PATIENT ASSESSMENT ROUTES
# ======================

@login_required_auth0
@app.route('/patients/<int:patient_id>/assessment', methods=['GET', 'POST'])
def patient_assessment(patient_id):
    """View and manage patient assessment"""
    try:
        # Get patient details
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        
        if request.method == 'POST':
            # Handle assessment form submission
            assessment_data = {
                'patient_id': patient_id,
                'maxilla': request.form.get('maxilla') or None,
                'mand': request.form.get('mand') or None,
                'profile': request.form.get('profile') or None,
                'disharmony': request.form.get('disharmony') or None,
                'lfh': request.form.get('lfh') or None,
                'md_plane': request.form.get('md_plane') or None,
                'frontal': request.form.get('frontal') or None,
                'md': request.form.get('md') or None,
                'lips': request.form.get('lips') or None,
                'mx': request.form.get('mx') or None,
                'md_soft_tissue': request.form.get('md_soft_tissue') or None,
                'nla': request.form.get('nla') or None,
                'smile': request.form.get('smile') or None,
                'nose': request.form.get('nose') or None,
                'chin': request.form.get('chin') or None,
                'bitmax_appearance': request.form.get('bitmax_appearance') or None,
                'mouth_breather': request.form.get('mouth_breather') or None,
                'max_op': request.form.get('max_op') or None,
                'laterl_rt': request.form.get('laterl_rt') or None,
                'laterl_lt': request.form.get('laterl_lt') or None,
                'tmj_right': request.form.get('tmj_right') or None,
                'tmj_left': request.form.get('tmj_left') or None,
                'palpation_pain': request.form.get('palpation_pain') or None,
                'cr_co_shift_amount': request.form.get('cr_co_shift_amount') or None,
                'cr_co_shift_direction': request.form.get('cr_co_shift_direction') or None,
                'interferences_cr': request.form.get('interferences_cr') or None,
                'interferences_bal_l': request.form.get('interferences_bal_l') or None,
                'interferences_bal_r': request.form.get('interferences_bal_r') or None,
                'pain': request.form.get('pain') or None,
                'clenching': request.form.get('clenching') or None,
                'brux': request.form.get('brux') or None,
                'teeth_worn': request.form.get('teeth_worn') or None
            }
            
            # Check if assessment already exists
            existing_assessment = get_supabase().table('assessment').select('id').eq('patient_id', patient_id).execute()
            
            if existing_assessment.data:
                # Update existing assessment
                try:
                    update_response = get_supabase().table('assessment').update(assessment_data).eq('patient_id', patient_id).execute()
                    if update_response.data:
                        flash('Assessment updated successfully!', 'success')
                    else:
                        flash('Error updating assessment.', 'error')
                except Exception as e:
                    flash(f'Error updating assessment: {str(e)}', 'error')
            else:
                # Create new assessment
                try:
                    create_response = get_supabase().table('assessment').insert(assessment_data).execute()
                    if create_response.data:
                        flash('Assessment created successfully!', 'success')
                    else:
                        flash('Error creating assessment.', 'error')
                except Exception as e:
                    flash(f'Error creating assessment: {str(e)}', 'error')
            
            return redirect(url_for('patient_detail', patient_id=patient_id, tab='assessment'))
        
        # Get existing assessment data
        assessment_response = get_supabase().table('assessment').select('*').eq('patient_id', patient_id).execute()
        assessment = assessment_response.data[0] if assessment_response.data else None
        
        return render_template('patient_assessment.html', patient=patient, assessment=assessment)
        
    except Exception as e:
        flash('Error loading assessment.', 'error')
        return redirect(url_for('patient_detail', patient_id=patient_id))

@login_required_auth0
@app.route('/patients/<int:patient_id>/edit', methods=['GET', 'POST'])
@login_required_auth0
def edit_patient(patient_id):
    if request.method == 'POST':
        try:
            patient_data = {
                'first_name': request.form.get('first_name'),
                'last_name': request.form.get('last_name'),
                'email': request.form.get('email'),
                'phone': request.form.get('phone'),
                'date_of_birth': request.form.get('date_of_birth'),
                'address': request.form.get('address'),
                'insurance_provider': request.form.get('insurance_provider'),
                'insurance_policy_number': request.form.get('insurance_policy_number'),
                'emergency_contact_name': request.form.get('emergency_contact_name'),
                'emergency_contact_phone': request.form.get('emergency_contact_phone'),
                'medical_history': request.form.get('medical_history'),
                'notes': request.form.get('notes'),
                'status': request.form.get('status'),
                # Medical History fields
                'bleeding_disorders': request.form.get('bleeding_disorders') == 'true' if request.form.get('bleeding_disorders') else None,
                'hepatitis': request.form.get('hepatitis') == 'true' if request.form.get('hepatitis') else None,
                'diabetes': request.form.get('diabetes') == 'true' if request.form.get('diabetes') else None,
                'epilepsy': request.form.get('epilepsy') == 'true' if request.form.get('epilepsy') else None,
                'headaches': request.form.get('headaches') == 'true' if request.form.get('headaches') else None,
                'rheumatic_fever': request.form.get('rheumatic_fever') == 'true' if request.form.get('rheumatic_fever') else None,
                'medications': request.form.get('medications'),
                'communicable_infection_or_disease': request.form.get('communicable_infection_or_disease'),
                'heart_abnormalities': request.form.get('heart_abnormalities'),
                'extra_medical_information': request.form.get('extra_medical_information'),
                # Consent form
                'consent_agreed': request.form.get('consent_checkbox') == 'on',
                # Dental History fields
                'reason_for_coming': request.form.get('reason_for_coming'),
                'prior_treatment': request.form.get('prior_treatment'),
                'grind_teeth': request.form.get('grind_teeth') == 'true' if request.form.get('grind_teeth') else None,
                'difficulty_opening_mouth': request.form.get('difficulty_opening_mouth') == 'true' if request.form.get('difficulty_opening_mouth') else None,
                'noises_from_jaw_joints': request.form.get('noises_from_jaw_joints') == 'true' if request.form.get('noises_from_jaw_joints') else None,
                'ear_or_cheek_pain': request.form.get('ear_or_cheek_pain') == 'true' if request.form.get('ear_or_cheek_pain') else None,
                'pain_chewing_or_yawning': request.form.get('pain_chewing_or_yawning') == 'true' if request.form.get('pain_chewing_or_yawning') else None,
                'uncomfortable_or_unusual_bite': request.form.get('uncomfortable_or_unusual_bite') == 'true' if request.form.get('uncomfortable_or_unusual_bite') else None,
                'injury_to_jaw_head_or_neck': request.form.get('injury_to_jaw_head_or_neck') == 'true' if request.form.get('injury_to_jaw_head_or_neck') else None,
                'arthritis': request.form.get('arthritis') == 'true' if request.form.get('arthritis') else None,
                'temporomandibular_disorder': request.form.get('temporomandibular_disorder') == 'true' if request.form.get('temporomandibular_disorder') else None,
                'thumb_sucking': request.form.get('thumb_sucking') == 'true' if request.form.get('thumb_sucking') else None,
                'lip_biting_or_sucking': request.form.get('lip_biting_or_sucking') == 'true' if request.form.get('lip_biting_or_sucking') else None,
                'tonsils_and_adenoids_removed': request.form.get('tonsils_and_adenoids_removed') == 'true' if request.form.get('tonsils_and_adenoids_removed') else None,
                'trouble_breathing_through_nose': request.form.get('trouble_breathing_through_nose') == 'true' if request.form.get('trouble_breathing_through_nose') else None,
                'puberty': request.form.get('puberty') == 'true' if request.form.get('puberty') else None
            }
            
            # Remove any None values
            patient_data = {k: v for k, v in patient_data.items() if v is not None and v != ''}
            
            response = get_supabase().table('patients').update(patient_data).eq('id', patient_id).execute()
            
            if response.data:
                flash('Patient information updated successfully!', 'success')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            else:
                flash('Error updating patient information.', 'error')
        except Exception as e:
            flash('Error updating patient information.', 'error')
    
    # GET request - show edit form
    try:
        response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = response.data
        if not patient:
            flash('Patient not found.', 'error')
            return redirect(url_for('patients'))
        
        return render_template('patient_edit.html', patient=patient)
    except Exception as e:
        flash('Error loading patient information.', 'error')
        return redirect(url_for('patients'))

@login_required_auth0
@app.route('/appointments')
@login_required_auth0
def appointments():
    try:
        # Get pagination parameters
        page = int(request.args.get('page', 1))
        per_page = 20
        offset = (page - 1) * per_page
        
        # Get date filter parameters
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        
        # Build query with date filtering
        appointments_query = get_supabase().table('appointments').select('*, patients(first_name, last_name, email)')
        
        # Apply date filters if provided
        if start_date:
            appointments_query = appointments_query.gte('appointment_date', start_date + 'T00:00:00')
        if end_date:
            appointments_query = appointments_query.lte('appointment_date', end_date + 'T23:59:59')
        
        # Get total count for pagination with filters
        count_query = get_supabase().table('appointments').select('id', count='exact')
        if start_date:
            count_query = count_query.gte('appointment_date', start_date + 'T00:00:00')
        if end_date:
            count_query = count_query.lte('appointment_date', end_date + 'T23:59:59')
        
        count_response = count_query.execute()
        total_count = count_response.count if count_response.count else 0
        total_pages = (total_count + per_page - 1) // per_page
        
        # Get appointments with pagination and filters
        response = appointments_query.order('appointment_date', desc=True).range(offset, offset + per_page - 1).execute()
        
        appointments = response.data if response.data else []
        
        # Enhance appointments with staff email information
        staff_list = get_auth0_staff()
        staff_dict = {staff["id"]: {"name": f"{staff["first_name"]} {staff["last_name"]}".strip(), "email": staff["email"]} for staff in staff_list}
        
        for appointment in appointments:
            if appointment.get('user_id') and appointment['user_id'] in staff_dict:
                appointment["staff_name"] = staff_dict[appointment["user_id"]]["name"] if staff_dict[appointment["user_id"]]["name"] else staff_dict[appointment["user_id"]]["email"]
            else:
                appointment["staff_name"] = None
        
        current_user = get_current_user()
        return render_template('appointments.html', 
                             appointments=appointments,
                             current_page=page,
                             total_pages=total_pages,
                             has_prev=page > 1,
                             has_next=page < total_pages,
                             prev_page=page - 1 if page > 1 else None,
                             next_page=page + 1 if page < total_pages else None,
                             start_date=start_date,
                             end_date=end_date,
                             total_count=total_count,
                             current_user=current_user)
    except Exception as e:
        print(f"DEBUG: Error loading appointments: {e}")
        flash('Error loading appointments.', 'error')
        current_user = get_current_user()
        return render_template('appointments.html', 
                             appointments=[],
                             current_page=1,
                             total_pages=1,
                             has_prev=False,
                             has_next=False,
                             prev_page=None,
                             next_page=None,
                             start_date=None,
                             end_date=None,
                             total_count=0,
                             current_user=current_user)

@login_required_auth0
@app.route('/appointments/new', methods=['GET', 'POST'])
@login_required_auth0
def new_appointment():
    if request.method == 'POST':
        try:
            appointment_data = {
                'patient_id': request.form.get('patient_id'),
                'appointment_date': request.form.get('appointment_date'),
                'appointment_type': request.form.get('appointment_type'),
                'duration_minutes': int(request.form.get('duration_minutes', 30)),
                'chair': request.form.get('chair'),
                'notes': request.form.get('notes'),
                'status': 'scheduled'  # Default status for new appointments
            }
            
            # Only add staff assignment if provided
            staff_id = request.form.get('assigned_staff_id')
            if staff_id and staff_id.strip():
                appointment_data['user_id'] = staff_id
            
            # Remove None values to avoid database issues
            appointment_data = {k: v for k, v in appointment_data.items() if v is not None and v != ''}
            
            response = get_supabase().table('appointments').insert(appointment_data).execute()
            
            if response.data:
                flash('Appointment scheduled successfully!', 'success')
                return redirect(url_for('appointments'))
            else:
                flash('Error scheduling appointment.', 'error')
        except Exception as e:
            print(f"DEBUG: Appointment scheduling error: {str(e)}")
            import traceback
            traceback.print_exc()
            flash(f'Error scheduling appointment: {str(e)}', 'error')
    
    # Get patients and staff for form
    try:
        patients = get_supabase().table('patients').select('id, first_name, last_name').eq('status', 'active').order('last_name').execute()
        appointment_types = get_appointment_types()
        staff = get_auth0_staff()
        duration_options = get_duration_options()
        
        # Check for prefilled datetime from calendar click
        prefill_datetime = request.form.get('prefill_datetime') or request.args.get('prefill_datetime', '')
        
        # Handle separate date, hour, minute parameters from day click modal
        if not prefill_datetime:
            date_param = request.args.get('date', '')
            hour_param = request.args.get('hour', '')
            minute_param = request.args.get('minute', '')
            
            if date_param and hour_param and minute_param:
                try:
                    # Convert to proper datetime-local format (YYYY-MM-DDTHH:MM)
                    from datetime import datetime
                    dt = datetime.fromisoformat(date_param.replace('Z', '+00:00'))
                    prefill_datetime = dt.strftime('%Y-%m-%dT%H:%M')
                except Exception as e:
                    print(f"Error parsing datetime parameters: {e}")
                    prefill_datetime = ''
        
        return render_template('appointment_form.html', 
                             patients=patients.data, 
                             staff=staff, 
                             prefill_datetime=prefill_datetime,
                             duration_options=duration_options,
                             appointment_types=appointment_types,
                             chairs=get_chairs())
    except Exception as e:
        flash('Error loading form data.', 'error')
        return render_template('appointment_form.html', patients=[], staff=[], duration_options=get_duration_options(), appointment_types=get_appointment_types())

@login_required_auth0
@app.route('/appointments/<int:appointment_id>/edit', methods=['GET', 'POST'])
@login_required_auth0
def edit_appointment(appointment_id):
    if request.method == 'POST':
        try:
            appointment_data = {
                'patient_id': request.form.get('patient_id'),
                'appointment_date': request.form.get('appointment_date'),
                'appointment_type': request.form.get('appointment_type'),
                'duration_minutes': int(request.form.get('duration_minutes', 30)),
                'status': request.form.get('status'),
                'chair': request.form.get('chair'),
                'notes': request.form.get('notes')
            }
            
            print(f"DEBUG: Updating appointment {appointment_id} with data: {appointment_data}")
            
            # Only add staff assignment if provided
            staff_id = request.form.get('staff_id')
            if staff_id and staff_id.strip():
                appointment_data['user_id'] = staff_id
            
            # Remove None values to avoid database issues
            appointment_data = {k: v for k, v in appointment_data.items() if v is not None and v != ''}
            
            response = get_supabase().table('appointments').update(appointment_data).eq('id', appointment_id).execute()
            
            print(f"DEBUG: Supabase response: {response}")
            
            if response.data:
                flash('Appointment updated successfully!', 'success')
                return redirect(url_for('appointments'))
            else:
                flash('Error updating appointment.', 'error')
        except Exception as e:
            print(f"DEBUG: Error updating appointment: {e}")
            flash(f'Error updating appointment: {str(e)}', 'error')
    
    # Get appointment data
    try:
        appointment_response = get_supabase().table('appointments').select('*, patients(id, first_name, last_name)').eq('id', appointment_id).single().execute()
        
        if not appointment_response.data:
            flash('Appointment not found.', 'error')
            return redirect(url_for('appointments'))
        
        appointment = appointment_response.data
        
        # Debug: Check what status values exist in the database
        all_appointments = get_supabase().table('appointments').select('status').execute()
        unique_statuses = set(appt['status'] for appt in all_appointments.data if appt.get('status'))
        print(f"DEBUG: Existing status values in database: {unique_statuses}")
        print(f"DEBUG: Current appointment status: '{appointment.get('status')}'")
        
        # Get patients and staff for form
        patients = get_supabase().table('patients').select('id, first_name, last_name').eq('status', 'active').order('last_name').execute()
        staff = get_auth0_staff()
        appointment_types = get_appointment_types()
        duration_options = get_duration_options()
        
        return render_template('appointment_edit.html', 
                             appointment=appointment,
                             patients=patients.data, 
                             staff=staff,
                             duration_options=duration_options,
                             appointment_types=appointment_types,
                             chairs=get_chairs())
    except Exception as e:
        flash('Error loading appointment.', 'error')
        return redirect(url_for('appointments'))

# API endpoints for dynamic data
@app.route('/api/patients/search')
@login_required_auth0
def api_patient_search():
    query = request.args.get('q', '')
    try:
        response = get_supabase().table('patients').select('id, first_name, last_name, email, phone').ilike('first_name', f'%{query}%').eq('status', 'active').limit(10).execute()
        return jsonify(response.data)
    except:
        return jsonify([])

@app.route('/api/send-reminder', methods=['POST'])
@login_required_auth0
def send_email_reminder():
    try:
        data = request.get_json()
        appointment_id = data.get('appointment_id')
        patient_email = data.get('patient_email')
        patient_name = data.get('patient_name')
        
        # Get appointment details
        appointment_response = get_supabase().table('appointments').select('*, patients(first_name, last_name)').eq('id', appointment_id).single().execute()
        
        if not appointment_response.data:
            return jsonify({'success': False, 'error': 'Appointment not found'})
        
        appointment = appointment_response.data
        
        # Format appointment date
        appointment_date = datetime.fromisoformat(appointment['appointment_date'].replace('Z', '+00:00'))
        formatted_date = appointment_date.strftime('%B %d, %Y at %I:%M %p')
        
        # Create email content
        subject = f"Appointment Reminder - {appointment['appointment_type']}"

        # Create HTML email content
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: 'Inter', Arial, sans-serif; line-height: 1.6; color: #333; }}
                .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: #000; color: white; padding: 20px; text-align: center; }}
                .content {{ padding: 20px; background: #f9f9f9; }}
                .appointment-details {{ background: white; padding: 15px; border-radius: 8px; margin: 15px 0; }}
                .footer {{ text-align: center; padding: 20px; font-size: 14px; color: #666; }}
                .btn {{ background: #000; color: white; padding: 10px 20px; text-decoration: none; border-radius: 4px; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <h1>BRACES ON COLLEGE</h1>
                    <p>Appointment Reminder</p>
                </div>
                <div class="content">
                    <h2>Hello {patient_name}!</h2>
                    <p>This is a friendly reminder about your upcoming appointment.</p>

                    <div class="appointment-details">
                        <h3>Appointment Details</h3>
                        <p><strong>Date & Time:</strong> {formatted_date}</p>
                        <p><strong>Type:</strong> {appointment['appointment_type']}</p>
                        <p><strong>Duration:</strong> {appointment['duration_minutes']} minutes</p>
                    </div>

                    <p><strong>Important:</strong> Please arrive 15 minutes early for check-in.</p>
                    <p>If you need to reschedule or cancel, please contact us as soon as possible.</p>
                </div>
                <div class="footer">
                    <p><strong>Braces on College</strong></p>
                    <p>Phone: (416) 555-BRACE | Email: info@bracesoncollege.com</p>
                    <p>Creating beautiful smiles, one patient at a time.</p>
                </div>
            </div>
        </body>
        </html>
        """

        # Send email via SendGrid
        if sendgrid_api_key:
            try:
                message = Mail(
                    from_email=from_email,
                    to_emails=patient_email,
                    subject=subject,
                    html_content=html_content
                )

                # Initialize SendGrid client with SSL fix for macOS
                import ssl
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                
                # Fix SSL certificate issue on macOS for local development
                if hasattr(ssl, '_create_unverified_context'):
                    ssl._create_default_https_context = ssl._create_unverified_context
                
                sg = SendGridAPIClient(api_key=sendgrid_api_key)
                response = sg.send(message)

                return jsonify({
                    'success': True,
                    'message': f'Email reminder sent successfully to {patient_email}',
                    'sendgrid_status': response.status_code
                })

            except Exception as e:
                return jsonify({
                    'success': False,
                    'error': f'SendGrid error: {str(e)}'
                })
        else:
            # Fallback: Log email if SendGrid not configured
            print(f"EMAIL REMINDER (SendGrid not configured)")
            print(f"TO: {patient_email}")
            print(f"SUBJECT: {subject}")
            print(f"HTML: {html_content[:200]}...")

            return jsonify({
                'success': True,
                'message': f'Email logged (SendGrid not configured). Check console.',
                'note': 'Configure SENDGRID_API_KEY to send real emails'
            })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

# ======================
# PATIENT IMAGE ROUTES
# ======================

@app.route('/api/patient/<int:patient_id>/upload-image', methods=['POST'])
@login_required_auth0
def upload_patient_image(patient_id):
    """Upload an image for a patient"""
    try:
        # Check if patient exists
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        if not patient_response.data:
            return jsonify({'success': False, 'error': 'Patient not found'})

        # Check if file was uploaded
        if 'image' not in request.files:
            return jsonify({'success': False, 'error': 'No image file provided'})

        file = request.files['image']
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No image file selected'})

        # Validate file type
        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
        if not file.filename.lower().split('.')[-1] in allowed_extensions:
            return jsonify({'success': False, 'error': 'Invalid file type. Please upload PNG, JPG, JPEG, GIF, or WEBP files.'})

        # Validate file size (max 5MB)
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        if file_size > 5 * 1024 * 1024:  # 5MB limit
            return jsonify({'success': False, 'error': 'File too large. Maximum size is 5MB.'})

        # Get patient data to create folder path
        patient = patient_response.data
        folder_name = create_patient_folder_name(
            patient['first_name'], 
            patient['last_name'], 
            patient['date_of_birth']
        )
        
        # Generate unique filename with folder path
        file_extension = file.filename.lower().split('.')[-1]
        unique_filename = f"{folder_name}/patient_{patient_id}_{uuid.uuid4().hex}.{file_extension}"
        
        # Upload to Supabase Storage
        file_data = file.read()
        
        # Upload file to Supabase storage bucket
        try:
            # Use service role key for storage operations (bypasses RLS)
            service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            if not service_role_key:
                return jsonify({'success': False, 'error': 'Service role key not configured'})
            
            # Create a Supabase client with service role key for storage operations
            from supabase import create_client
            storage_client = create_client(supabase_url, service_role_key)
            
            storage_response = storage_client.storage.from_("patient-images").upload(
                unique_filename, 
                file_data,
                file_options={"content-type": f"image/{file_extension}"}
            )
            
            # Check if upload was successful
            if hasattr(storage_response, 'error') and storage_response.error:
                return jsonify({'success': False, 'error': f'Upload failed: {storage_response.error}'})
            
        except Exception as upload_error:
            return jsonify({'success': False, 'error': f'Upload failed: {str(upload_error)}'})

        # Store the filename path for database storage (no need for signed URL)
        public_url = f"patient-images/{unique_filename}"
        
        # Get description from form data
        description = request.form.get('description', '').strip()
        
        # Update patient record with new image URL
        current_images = patient_response.data.get('image_urls', []) or []
        updated_images = current_images + [public_url]
        
        update_response = get_supabase().table('patients').update({
            'image_urls': updated_images
        }).eq('id', patient_id).execute()
        
        if update_response.data:
            # Save image description
            if description:
                descriptions = get_image_descriptions(patient_id)
                descriptions[public_url] = description
                save_image_descriptions(patient_id, descriptions)
            
            return jsonify({
                'success': True, 
                'message': 'Image uploaded successfully',
                'image_url': public_url,
                'description': description,
                'total_images': len(updated_images)
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to update patient record'})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/patient/<int:patient_id>/delete-image', methods=['DELETE'])
@login_required_auth0
def delete_patient_image(patient_id):
    """Delete an image for a patient"""
    try:
        data = request.get_json()
        image_url = data.get('image_url')
        
        if not image_url:
            return jsonify({'success': False, 'error': 'No image URL provided'})

        # Get patient data
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        if not patient_response.data:
            return jsonify({'success': False, 'error': 'Patient not found'})

        # Extract filename from URL (including folder path)
        # URL format: https://...supabase.co/storage/v1/object/public/patient-images/folder_name/filename
        url_parts = image_url.split('/')
        bucket_index = url_parts.index('patient-images')
        if bucket_index + 1 < len(url_parts):
            filename = '/'.join(url_parts[bucket_index + 1:]).split('?')[0]  # Remove query params
        else:
            filename = image_url.split('/')[-1].split('?')[0]  # Fallback to old method
        
        # Delete from Supabase Storage
        delete_response = get_supabase().storage.from_("patient-images").remove([filename])
        
        # Update patient record (remove image URL from array)
        current_images = patient_response.data.get('image_urls', []) or []
        updated_images = [url for url in current_images if url != image_url]
        
        update_response = get_supabase().table('patients').update({
            'image_urls': updated_images
        }).eq('id', patient_id).execute()
        
        if update_response.data:
            return jsonify({
                'success': True, 
                'message': 'Image deleted successfully',
                'total_images': len(updated_images)
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to update patient record'})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/patient/<int:patient_id>/image/<path:filename>')
@login_required_auth0
def serve_patient_image(patient_id, filename):
    """Serve a patient image through authenticated access"""
    try:
        # Verify the patient exists and user has access
        patient_response = get_supabase().table('patients').select('id').eq('id', patient_id).single().execute()
        if not patient_response.data:
            return jsonify({'error': 'Patient not found'}), 404
        
        # Use service role key for storage operations (bypasses RLS)
        service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not service_role_key:
            return jsonify({'error': 'Service role key not configured'}), 500
        
        # Create a Supabase client with service role key for storage operations
        from supabase import create_client
        storage_client = create_client(supabase_url, service_role_key)
        
        # Download file from storage
        file_data = storage_client.storage.from_("patient-images").download(filename)
        
        if file_data:
            # Determine content type based on file extension
            file_extension = filename.lower().split('.')[-1]
            content_type_map = {
                'jpg': 'image/jpeg',
                'jpeg': 'image/jpeg', 
                'png': 'image/png',
                'gif': 'image/gif',
                'webp': 'image/webp'
            }
            content_type = content_type_map.get(file_extension, 'application/octet-stream')
            
            from flask import Response
            return Response(
                file_data,
                mimetype=content_type,
                headers={'Cache-Control': 'private, max-age=3600'}  # Cache for 1 hour
            )
        else:
            return jsonify({'error': 'File not found'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/patient/<int:patient_id>/images', methods=['GET'])
@login_required_auth0
def get_patient_images(patient_id):
    """Get all images for a patient with descriptions"""
    try:
        patient_response = get_supabase().table('patients').select('image_urls').eq('id', patient_id).single().execute()
        
        if not patient_response.data:
            return jsonify({'success': False, 'error': 'Patient not found'})

        images = patient_response.data.get('image_urls', []) or []
        descriptions = get_image_descriptions(patient_id)
        
        # Create image objects with descriptions and authenticated URLs
        image_objects = []
        for image_url in images:
            # Extract filename from the stored URL
            if image_url.startswith('patient-images/'):
                # This is a stored filename path
                filename = image_url.replace('patient-images/', '')
            else:
                # This is a full URL, extract filename
                url_parts = image_url.split('/')
                bucket_index = url_parts.index('patient-images')
                if bucket_index + 1 < len(url_parts):
                    filename = '/'.join(url_parts[bucket_index + 1:]).split('?')[0]
                else:
                    filename = image_url.split('/')[-1].split('?')[0]
            
            # Create authenticated URL using our serve endpoint
            authenticated_url = f"/api/patient/{patient_id}/image/{filename}"
            
            image_objects.append({
                'url': authenticated_url,
                'description': descriptions.get(image_url, ''),  # Use original URL as key for descriptions
                'filename': filename.split('/')[-1]  # Extract just the filename for download
            })
        
        return jsonify({
            'success': True,
            'images': image_objects,
            'total_count': len(image_objects)
        })

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})
@app.route('/api/patient/<int:patient_id>/update-image-description', methods=['PUT'])
@login_required_auth0
def update_image_description(patient_id):
    """Update description for a specific image"""
    try:
        data = request.json
        image_url = data.get('image_url')
        description = data.get('description', '').strip()
        
        if not image_url:
            return jsonify({'success': False, 'error': 'Image URL is required'})
        
        # Get current descriptions
        descriptions = get_image_descriptions(patient_id)
        
        # If this is an authenticated URL, we need to find the original URL
        original_url = image_url
        if image_url.startswith(f'/api/patient/{patient_id}/image/'):
            # This is an authenticated URL, find the original URL
            filename = image_url.replace(f'/api/patient/{patient_id}/image/', '')
            
            # Get patient's image URLs to find the original
            patient_response = get_supabase().table('patients').select('image_urls').eq('id', patient_id).single().execute()
            if patient_response.data:
                for original_image_url in patient_response.data.get('image_urls', []):
                    # Extract filename from original URL
                    if original_image_url.startswith('patient-images/'):
                        original_filename = original_image_url.replace('patient-images/', '')
                    else:
                        url_parts = original_image_url.split('/')
                        bucket_index = url_parts.index('patient-images')
                        if bucket_index + 1 < len(url_parts):
                            original_filename = '/'.join(url_parts[bucket_index + 1:]).split('?')[0]
                        else:
                            original_filename = original_image_url.split('/')[-1].split('?')[0]
                    
                    if original_filename == filename:
                        original_url = original_image_url
                        break
        
        # Update the description using the original URL as key
        descriptions[original_url] = description
        
        # Save updated descriptions
        if save_image_descriptions(patient_id, descriptions):
            return jsonify({
                'success': True,
                'message': 'Description updated successfully'
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to save description'})
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/patient/<int:patient_id>/download-image', methods=['GET'])
@login_required_auth0
def download_patient_image(patient_id):
    """Download a patient image"""
    try:
        image_url = request.args.get('url')
        if not image_url:
            return jsonify({'success': False, 'error': 'Image URL is required'}), 400
        
        # Extract filename from URL (including folder path)
        filename = None
        if image_url.startswith(f'/api/patient/{patient_id}/image/'):
            # This is an authenticated URL
            filename = image_url.replace(f'/api/patient/{patient_id}/image/', '')
        elif image_url.startswith('patient-images/'):
            # This is a stored filename path
            filename = image_url.replace('patient-images/', '')
        else:
            # This is an original public URL
            url_parts = image_url.split('/')
            bucket_index = url_parts.index('patient-images')
            if bucket_index + 1 < len(url_parts):
                filename = '/'.join(url_parts[bucket_index + 1:]).split('?')[0]
            else:
                filename = image_url.split('/')[-1].split('?')[0]
        
        # Use service role key for storage operations (bypasses RLS)
        service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        if not service_role_key:
            return jsonify({'success': False, 'error': 'Service role key not configured'}), 500
        
        # Create a Supabase client with service role key for storage operations
        from supabase import create_client
        storage_client = create_client(supabase_url, service_role_key)
        
        # Download file from storage
        file_data = storage_client.storage.from_("patient-images").download(filename)
        
        if file_data:
            # Get patient info for filename
            patient_response = get_supabase().table('patients').select('first_name, last_name').eq('id', patient_id).single().execute()
            patient_name = "patient"
            if patient_response.data:
                patient_name = f"{patient_response.data['first_name']}_{patient_response.data['last_name']}"
            
            # Create download filename
            download_filename = f"{patient_name}_{filename.split('/')[-1]}"
            
            from flask import Response
            return Response(
                file_data,
                mimetype='application/octet-stream',
                headers={'Content-Disposition': f'attachment; filename="{download_filename}"'}
            )
        else:
            return jsonify({'success': False, 'error': 'File not found'}), 404
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500



# Template filters
@app.template_filter('datetime')
def datetime_filter(value):
    if value:
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%B %d, %Y at %I:%M %p')
        except:
            return value
    return ''

@app.template_filter('date')
def date_filter(value):
    if value:
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%B %d, %Y')
        except:
            return value
    return ''

@app.template_filter('time')
def time_filter(value):
    if value:
        try:
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.strftime('%I:%M %p')
        except:
            return value
    return ''

# Context processor to make current user available in templates
@app.context_processor
def inject_user():
    return {'current_user': get_current_user()}

# ===========================================
# TREATMENT & PAYMENT ROUTES
# ===========================================

@login_required_auth0
@app.route('/patients/<int:patient_id>/treatments/new', methods=['GET', 'POST'])
@login_required_auth0
def add_treatment(patient_id):
    if request.method == 'POST':
        try:
            treatment_data = {
                'patient_id': patient_id,
                'treatment_name': request.form.get('treatment_name'),
                'description': request.form.get('description'),
                'total_cost': float(request.form.get('total_cost', 0))
            }
            
            response = get_supabase().table('treatments').insert(treatment_data).execute()
            
            if response.data:
                flash('Treatment added successfully!', 'success')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            else:
                flash('Error adding treatment.', 'error')
        except Exception as e:
            print(f"DEBUG: Error adding treatment: {e}")
            
            # Parse the error to provide user-friendly messages
            error_message = "There was an issue adding the treatment. "
            
            if hasattr(e, 'args') and len(e.args) > 0:
                error_str = str(e.args[0])
                
                if 'not-null constraint' in error_str:
                    error_message += "Please fill in all required fields (Treatment Name and Total Cost)."
                elif 'value too long' in error_str:
                    error_message += "One or more fields contain too much text. Please shorten your entries."
                elif 'invalid input syntax' in error_str:
                    error_message += "Please enter a valid number for the total cost."
                else:
                    error_message += "Please check your entries and try again."
            else:
                error_message += "Please check your entries and try again."
            
            flash(error_message, 'error')
    
    # GET request - show form
    try:
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        if not patient:
            flash('Patient not found.', 'error')
            return redirect(url_for('patients'))
        
        return render_template('treatment_form.html', patient=patient)
    except Exception as e:
        flash('Error loading patient.', 'error')
        return redirect(url_for('patients'))

@login_required_auth0
@app.route('/patients/<int:patient_id>/payments/new', methods=['GET', 'POST'])
@login_required_auth0
def add_payment(patient_id):
    if request.method == 'POST':
        try:
            payment_data = {
                'patient_id': patient_id,
                'treatment_id': request.form.get('treatment_id') if request.form.get('treatment_id') else None,
                'amount': float(request.form.get('amount', 0)),
                'payment_method': request.form.get('payment_method', 'cash'),
                'payment_date': request.form.get('payment_date'),
                'notes': request.form.get('notes')
            }
            
            response = get_supabase().table('payments').insert(payment_data).execute()
            
            if response.data:
                flash('Payment recorded successfully!', 'success')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            else:
                flash('Error recording payment.', 'error')
        except Exception as e:
            flash('Error recording payment.', 'error')
    
    # GET request - show form
    try:
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        if not patient:
            flash('Patient not found.', 'error')
            return redirect(url_for('patients'))
        
        # Get patient's treatments for dropdown
        treatments_response = get_supabase().table('treatments').select('*').eq('patient_id', patient_id).eq('status', 'active').execute()
        treatments = treatments_response.data
        
        return render_template('payment_form.html', patient=patient, treatments=treatments)
    except Exception as e:
        flash('Error loading patient.', 'error')
        return redirect(url_for('patients'))

@login_required_auth0
@app.route('/patients/<int:patient_id>/treatments/<int:treatment_id>/edit', methods=['GET', 'POST'])
@login_required_auth0
def edit_treatment(patient_id, treatment_id):
    if request.method == 'POST':
        try:
            treatment_data = {
                'treatment_name': request.form.get('treatment_name'),
                'description': request.form.get('description'),
                'total_cost': float(request.form.get('total_cost', 0)),
                'status': request.form.get('status')
            }
            
            response = get_supabase().table('treatments').update(treatment_data).eq('id', treatment_id).execute()
            
            if response.data:
                flash('Treatment updated successfully!', 'success')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            else:
                flash('Error updating treatment.', 'error')
        except Exception as e:
            flash('Error updating treatment.', 'error')
    
    # GET request - show form
    try:
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        
        treatment_response = get_supabase().table('treatments').select('*').eq('id', treatment_id).single().execute()
        treatment = treatment_response.data
        
        if not patient or not treatment:
            flash('Patient or treatment not found.', 'error')
            return redirect(url_for('patients'))
        
        return render_template('treatment_edit.html', patient=patient, treatment=treatment)
    except Exception as e:
        flash('Error loading treatment.', 'error')
        return redirect(url_for('patient_detail', patient_id=patient_id))

@login_required_auth0
@app.route('/patients/<int:patient_id>/payments/<int:payment_id>/edit', methods=['GET', 'POST'])
@login_required_auth0
def edit_payment(patient_id, payment_id):
    if request.method == 'POST':
        try:
            payment_data = {
                'amount': float(request.form.get('amount', 0)),
                'payment_method': request.form.get('payment_method'),
                'payment_date': request.form.get('payment_date'),
                'treatment_id': request.form.get('treatment_id') if request.form.get('treatment_id') else None,
                'notes': request.form.get('notes')
            }
            
            response = get_supabase().table('payments').update(payment_data).eq('id', payment_id).execute()
            
            if response.data:
                flash('Payment updated successfully!', 'success')
                return redirect(url_for('patient_detail', patient_id=patient_id))
            else:
                flash('Error updating payment.', 'error')
        except Exception as e:
            flash('Error updating payment.', 'error')
    
    # GET request - show form
    try:
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        patient = patient_response.data
        
        payment_response = get_supabase().table('payments').select('*').eq('id', payment_id).single().execute()
        payment = payment_response.data
        
        treatments_response = get_supabase().table('treatments').select('*').eq('patient_id', patient_id).eq('status', 'active').execute()
        treatments = treatments_response.data
        
        if not patient or not payment:
            flash('Patient or payment not found.', 'error')
            return redirect(url_for('patients'))
        
        return render_template('payment_edit.html', patient=patient, payment=payment, treatments=treatments)
    except Exception as e:
        flash('Error loading payment.', 'error')
        return redirect(url_for('patient_detail', patient_id=patient_id))

@app.route('/api/delete-treatment', methods=['DELETE'])
@login_required_auth0
def delete_treatment():
    try:
        data = request.get_json()
        treatment_id = data.get('id')
        
        response = get_supabase().table('treatments').delete().eq('id', treatment_id).execute()
        
        if response.data:
            return jsonify({'success': True, 'message': 'Treatment deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Treatment not found'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/delete-payment', methods=['DELETE'])
@login_required_auth0
def delete_payment():
    try:
        data = request.get_json()
        payment_id = data.get('id')
        
        response = get_supabase().table('payments').delete().eq('id', payment_id).execute()
        
        if response.data:
            return jsonify({'success': True, 'message': 'Payment deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Payment not found'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

# Stripe Setup Intent Routes
@login_required_auth0


@app.route("/create_setup_intent", methods=["POST"])
def create_setup_intent():
    try:
        data = request.get_json()
        customer_name = data.get("customer_name")
        customer_email = data.get("customer_email")
        
        # Create or retrieve customer in Stripe (phone is now optional/removed)
        try:
            customer = stripe.Customer.create(
                name=customer_name,
                email=customer_email
            )
        except stripe.error.StripeError as e:
            # If customer already exists, retrieve them
            customers = stripe.Customer.list(email=customer_email, limit=1)
            if customers.data:
                customer = customers.data[0]
            else:
                return jsonify({"error": str(e)}), 400
        
        # Create setup intent
        intent = stripe.SetupIntent.create(
            customer=customer.id,
            payment_method_types=["card"],
            usage="off_session"
        )
        
        return jsonify({"client_secret": intent.client_secret})
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/payment_success")
def payment_success():
    return render_template("payment_success.html")

# Auth0 Authentication Routes
@app.route('/auth0/login')
def auth0_login():
    print("DEBUG: Auth0 login route hit!")
    return auth0_auth.login()

@app.route('/auth0/callback')
def auth0_callback():
    print("DEBUG: Auth0 callback route hit!")
    return auth0_auth.callback()
    

@app.route('/auth0/logout')
def auth0_logout():
    return auth0_auth.logout()

@app.route('/clear-session')
def clear_session():
    """Clear the session to force fresh login"""
    session.clear()
    print("DEBUG: Session cleared!")
    return redirect(url_for('auth0_login'))



# ======================
# PAYMENT STATUS CHECK
# ======================

@app.route('/api/supabase-token')
@login_required_auth0
def get_supabase_token():
    """Get Supabase JWT token for frontend use"""
    try:
        supabase_token = session.get('supabase_token')
        if supabase_token:
            return jsonify({
                'success': True,
                'token': supabase_token,
                'supabase_url': supabase_url
            })
        else:
            return jsonify({
                'success': False,
                'error': 'No Supabase token found'
            }), 404
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/patient/<int:patient_id>/payment-status')
@login_required_auth0
def check_patient_payment_status(patient_id):
    """Check if patient has payment methods set up in Stripe"""
    try:
        # Get patient information
        patient_response = get_supabase().table('patients').select('*').eq('id', patient_id).single().execute()
        
        if not patient_response.data:
            return jsonify({'success': False, 'error': 'Patient not found'})
        
        patient = patient_response.data
        
        # Check if patient has email (required for Stripe customer lookup)
        if not patient.get('email'):
            return jsonify({
                'success': True, 
                'has_payment_method': False,
                'reason': 'No email address'
            })
        
        # Look up customer in Stripe by email
        try:
            customers = stripe.Customer.list(email=patient['email'], limit=1)
            
            if not customers.data:
                return jsonify({
                    'success': True, 
                    'has_payment_method': False,
                    'reason': 'No Stripe customer found'
                })
            
            customer = customers.data[0]
            
            # Get payment methods for this customer
            payment_methods = stripe.PaymentMethod.list(
                customer=customer.id,
                type='card'
            )
            
            has_payment_method = len(payment_methods.data) > 0
            
            return jsonify({
                'success': True,
                'has_payment_method': has_payment_method,
                'customer_id': customer.id,
                'payment_method_count': len(payment_methods.data),
                'reason': 'Found payment methods' if has_payment_method else 'No payment methods found'
            })
            
        except stripe.error.StripeError as e:
            return jsonify({
                'success': False, 
                'error': f'Stripe error: {str(e)}'
            })
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# Settings Routes (Admin Only)
@app.route('/settings')
@login_required_auth0
@admin_required
def settings():
    """Admin settings page"""
    try:
        # Get all settings from database
        settings_response = get_supabase().table('settings').select('*').order('setting_key').execute()
        settings_list = settings_response.data if settings_response.data else []
        
        # Convert settings list to dictionary for easier access
        settings_dict = {setting['setting_key']: setting for setting in settings_list}
        
        current_user = get_current_user()
        return render_template('settings.html', settings=settings_dict, current_user=current_user)
    except Exception as e:
        flash(f'Error loading settings: {str(e)}', 'error')
        return redirect(url_for('dashboard'))

@app.route('/api/settings/<setting_key>', methods=['GET', 'PUT'])
@login_required_auth0
def api_setting(setting_key):
    """API endpoint for getting/updating individual settings"""
    current_user = get_current_user()
    
    if request.method == 'GET':
        try:
            setting_response = get_supabase().table('settings').select('*').eq('setting_key', setting_key).single().execute()
            if setting_response.data:
                return jsonify({'success': True, 'setting': setting_response.data})
            else:
                return jsonify({'success': False, 'error': 'Setting not found'}), 404
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500
    
    elif request.method == 'PUT':
        # Only admins can update settings
        if current_user.get('role') != 'admin':
            return jsonify({'success': False, 'error': 'Admin access required'}), 403
            
        try:
            data = request.json
            new_value = data.get('value')
            
            if not new_value:
                return jsonify({'success': False, 'error': 'Value is required'}), 400
            
            update_response = get_supabase().table('settings').update({
                'setting_value': new_value
            }).eq('setting_key', setting_key).execute()
            
            if update_response.data:
                return jsonify({'success': True, 'setting': update_response.data[0]})
            else:
                return jsonify({'success': False, 'error': 'Failed to update setting'}), 500
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/settings')
@login_required_auth0
def api_settings_all():
    """API endpoint for getting all settings"""
    try:
        settings_response = get_supabase().table('settings').select('*').order('setting_key').execute()
        return jsonify({'success': True, 'settings': settings_response.data if settings_response.data else []})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/settings/list/<setting_key>/add', methods=['POST'])
@login_required_auth0
@admin_required
def add_list_item(setting_key):
    """Add an item to a list-based setting"""
    try:
        data = request.json
        new_item = data.get('item')
        
        if not new_item:
            return jsonify({'success': False, 'error': 'Item is required'}), 400
        
        # Get current setting
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', setting_key).single().execute()
        
        if not setting_response.data:
            return jsonify({'success': False, 'error': 'Setting not found'}), 404
        
        # Parse current list
        current_list_str = setting_response.data['setting_value']
        current_list = ast.literal_eval(current_list_str)
        
        # Convert to int if durations, otherwise keep as string
        if setting_key == 'durations':
            try:
                new_item = int(new_item)
            except ValueError:
                return jsonify({'success': False, 'error': 'Duration must be a number'}), 400
            
            # Check if already exists
            if new_item in current_list:
                return jsonify({'success': False, 'error': 'This duration already exists'}), 400
        else:
            # Check if already exists (case insensitive for appointment types)
            if any(item.lower() == new_item.lower() for item in current_list):
                return jsonify({'success': False, 'error': 'This item already exists'}), 400
        
        # Add new item and sort
        current_list.append(new_item)
        if setting_key == 'durations':
            # Ensure all items are integers before sorting
            current_list = [int(x) for x in current_list]
            current_list.sort()  # Sort durations numerically
        
        # Update database
        updated_list_str = str(current_list)
        update_response = get_supabase().table('settings').update({
            'setting_value': updated_list_str
        }).eq('setting_key', setting_key).execute()
        
        if update_response.data:
            return jsonify({'success': True, 'list': current_list})
        else:
            return jsonify({'success': False, 'error': 'Failed to update setting'}), 500
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/settings/list/<setting_key>/remove', methods=['POST'])
@login_required_auth0
@admin_required
def remove_list_item(setting_key):
    """Remove an item from a list-based setting"""
    try:
        data = request.json
        item_to_remove = data.get('item')
        
        if not item_to_remove:
            return jsonify({'success': False, 'error': 'Item is required'}), 400
        
        # Get current setting
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', setting_key).single().execute()
        
        if not setting_response.data:
            return jsonify({'success': False, 'error': 'Setting not found'}), 404
        
        # Parse current list
        current_list_str = setting_response.data['setting_value']
        current_list = ast.literal_eval(current_list_str)
        
        # Convert to int if durations
        if setting_key == 'durations':
            try:
                item_to_remove = int(item_to_remove)
            except ValueError:
                return jsonify({'success': False, 'error': 'Duration must be a number'}), 400
        
        # Remove item
        if item_to_remove in current_list:
            current_list.remove(item_to_remove)
        else:
            return jsonify({'success': False, 'error': 'Item not found in list'}), 404
        
        # Update database
        updated_list_str = str(current_list)
        update_response = get_supabase().table('settings').update({
            'setting_value': updated_list_str
        }).eq('setting_key', setting_key).execute()
        
        if update_response.data:
            return jsonify({'success': True, 'list': current_list})
        else:
            return jsonify({'success': False, 'error': 'Failed to update setting'}), 500
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


# Helper function to get app name from settings
def get_app_name():
    """Get the application name from settings"""
    try:
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', 'app_name').single().execute()
        if setting_response.data:
            return setting_response.data['setting_value']
    except:
        pass
    return 'Braces on College'  # Default fallback

# Helper function to get duration options from settings
def get_duration_options():
    """Get appointment duration options from settings"""
    try:
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', 'durations').single().execute()
        if setting_response.data:
            durations_str = setting_response.data['setting_value']
            # Parse the Python list string to get the list of durations
            durations = [int(x) for x in ast.literal_eval(durations_str)]
            return durations
    except Exception as e:
        print(f"DEBUG: Error fetching durations from settings: {str(e)}")
        pass
    return [15, 30, 45, 60, 90]  # Default fallback

# Helper function to get appointment types from settings
def get_appointment_types():
    """Get appointment type options from settings"""
    try:
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', 'appointments').single().execute()
        if setting_response.data:
            appointments_str = setting_response.data['setting_value']
            # Parse the Python list string to get the list of appointment types
            appointment_types = ast.literal_eval(appointments_str)
            return appointment_types
    except Exception as e:
        print(f"DEBUG: Error fetching appointment types from settings: {str(e)}")
        pass
    return ['Initial Consultation', 'Follow-up', 'Emergency', 'Cleaning', 'Adjustment', 'Final Check-up']  # Default fallback
# Helper function to get chairs from settings
def get_chairs():
    """Get chair options from settings"""
    try:
        setting_response = get_supabase().table('settings').select('setting_value').eq('setting_key', 'chairs').single().execute()
        if setting_response.data:
            chairs_str = setting_response.data['setting_value']
            # Parse the Python list string to get the list of chairs
            chairs = ast.literal_eval(chairs_str)
            return chairs
    except Exception as e:
        print(f"DEBUG: Error fetching chairs from settings: {str(e)}")
        pass
    return ['Chair 1', 'Chair 2', 'Chair 3', 'Chair 4']  # Default fallback



# Make get_app_name available in templates
@app.context_processor
def inject_app_name():
    return dict(
        app_name=get_app_name(),
        stripe_publishable_key=os.environ.get("STRIPE_PUBLISHABLE_KEY", ""),
    )


# Email Scheduling Routes
@app.route('/email-schedules')
@login_required_auth0
def email_schedules():
    """Email schedules management page - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        # Get all email schedules
        schedules_response = get_supabase().table('email_schedules').select('*').order('created_at', desc=True).execute()
        schedules = schedules_response.data if schedules_response.data else []
        
        # Get schedule logs for each schedule
        for schedule in schedules:
            logs_response = get_supabase().table('email_schedule_logs').select('*').eq('schedule_id', schedule['id']).order('execution_time', desc=True).limit(5).execute()
            schedule['recent_logs'] = logs_response.data if logs_response.data else []
        
        # Ensure schedule_config is properly serialized for JavaScript
        for schedule in schedules:
            if isinstance(schedule.get('schedule_config'), dict):
                import json
                schedule['schedule_config'] = json.dumps(schedule['schedule_config'])
        
        return render_template('email_schedules.html', schedules=schedules, current_user=current_user)
        
    except Exception as e:
        flash('Error loading email schedules.', 'error')
        return render_template('email_schedules.html', schedules=[], current_user=current_user)


@app.route('/email-schedules/create', methods=['GET', 'POST'])
@login_required_auth0
def create_email_schedule():
    """Create new email schedule - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        try:
            # Get form data
            name = request.form.get('name')
            description = request.form.get('description', '')
            email_subject = request.form.get('email_subject')
            email_content = request.form.get('email_content')
            schedule_type = request.form.get('schedule_type')
            is_active = request.form.get('is_active') == 'on'
            
            # Build schedule config based on schedule type
            schedule_config = {}
            
            if schedule_type == 'appointment_reminder':
                schedule_config = {
                    'type': 'appointment_reminder',
                    'days_ahead': int(request.form.get('days_ahead', 7)),
                    'trigger_type': 'cron',
                    'hour': int(request.form.get('hour', 9)),
                    'minute': int(request.form.get('minute', 0)),
                    'day_of_week': '*'
                }
            elif schedule_type == 'custom':
                trigger_type = request.form.get('trigger_type')
                schedule_config = {
                    'type': 'custom',
                    'target_audience': request.form.get('target_audience', 'all_active_patients'),
                    'trigger_type': trigger_type
                }
                
                if trigger_type == 'cron':
                    schedule_config.update({
                        'year': request.form.get('year', '*'),
                        'month': request.form.get('month', '*'),
                        'day': request.form.get('day', '*'),
                        'day_of_week': request.form.get('day_of_week', '*'),
                        'hour': int(request.form.get('hour', 9)),
                        'minute': int(request.form.get('minute', 0))
                    })
                elif trigger_type == 'interval':
                    schedule_config.update({
                        'days': int(request.form.get('interval_days', 0)),
                        'hours': int(request.form.get('interval_hours', 0)),
                        'minutes': int(request.form.get('interval_minutes', 0))
                    })
                elif trigger_type == 'date':
                    run_date = request.form.get('run_date')
                    if run_date:
                        schedule_config['run_date'] = run_date
            
            # Create schedule in database
            schedule_data = {
                'name': name,
                'description': description,
                'email_subject': email_subject,
                'email_content': email_content,
                'schedule_type': schedule_type,
                'schedule_config': schedule_config,
                'is_active': is_active,
                'created_by': current_user['id']
            }
            
            response = get_supabase().table('email_schedules').insert(schedule_data).execute()
            
            if response.data:
                schedule_id = response.data[0]['id']
                
                # Schedule added to database - Cloud Scheduler will handle execution
                if is_active:
                    print(f"Email schedule \"{name}\" created and activated (Cloud Scheduler mode)")
                
                flash(f'Email schedule "{name}" created successfully!', 'success')
                return redirect(url_for('email_schedules'))
            else:
                flash('Error creating email schedule.', 'error')
                
        except Exception as e:
            flash(f'Error creating email schedule: {str(e)}', 'error')
    
    return render_template('create_email_schedule.html', current_user=current_user)


@app.route('/email-schedules/<int:schedule_id>/edit', methods=['GET', 'POST'])
@login_required_auth0
def edit_email_schedule(schedule_id):
    """Edit email schedule - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        # Get existing schedule
        schedule_response = get_supabase().table('email_schedules').select('*').eq('id', schedule_id).execute()
        if not schedule_response.data:
            flash('Email schedule not found.', 'error')
            return redirect(url_for('email_schedules'))
        
        schedule = schedule_response.data[0]
        
        if request.method == 'POST':
            try:
                # Get form data
                name = request.form.get('name')
                description = request.form.get('description', '')
                email_subject = request.form.get('email_subject')
                email_content = request.form.get('email_content')
                schedule_type = request.form.get('schedule_type')
                is_active = request.form.get('is_active') == 'on'
                
                # Build schedule config
                schedule_config = {}
                
                if schedule_type == 'appointment_reminder':
                    schedule_config = {
                        'type': 'appointment_reminder',
                        'days_ahead': int(request.form.get('days_ahead', 7)),
                        'trigger_type': 'cron',
                        'hour': int(request.form.get('hour', 9)),
                        'minute': int(request.form.get('minute', 0)),
                        'day_of_week': '*'
                    }
                elif schedule_type == 'custom':
                    trigger_type = request.form.get('trigger_type')
                    schedule_config = {
                        'type': 'custom',
                        'target_audience': request.form.get('target_audience', 'all_active_patients'),
                        'trigger_type': trigger_type
                    }
                    
                    if trigger_type == 'cron':
                        schedule_config.update({
                            'year': request.form.get('year', '*'),
                            'month': request.form.get('month', '*'),
                            'day': request.form.get('day', '*'),
                            'day_of_week': request.form.get('day_of_week', '*'),
                            'hour': int(request.form.get('hour', 9)),
                            'minute': int(request.form.get('minute', 0))
                        })
                    elif trigger_type == 'interval':
                        schedule_config.update({
                            'days': int(request.form.get('interval_days', 0)),
                            'hours': int(request.form.get('interval_hours', 0)),
                            'minutes': int(request.form.get('interval_minutes', 0))
                        })
                    elif trigger_type == 'date':
                        run_date = request.form.get('run_date')
                        if run_date:
                            schedule_config['run_date'] = run_date
                
                # Update schedule in database
                update_data = {
                    'name': name,
                    'description': description,
                    'email_subject': email_subject,
                    'email_content': email_content,
                    'schedule_type': schedule_type,
                    'schedule_config': schedule_config,
                    'is_active': is_active
                }
                
                response = get_supabase().table('email_schedules').update(update_data).eq('id', schedule_id).execute()
                
                if response.data:
                    # Schedule updated in database - Cloud Scheduler will handle execution
                    if is_active:
                        print(f"Email schedule \"{name}\" activated (Cloud Scheduler mode)")
                    else:
                        print(f"Email schedule \"{name}\" deactivated (Cloud Scheduler mode)")
                    
                    flash(f'Email schedule "{name}" updated successfully!', 'success')
                    return redirect(url_for('email_schedules'))
                else:
                    flash('Error updating email schedule.', 'error')
                    
            except Exception as e:
                flash(f'Error updating email schedule: {str(e)}', 'error')
        
        return render_template('edit_email_schedule.html', schedule=schedule, current_user=current_user)
        
    except Exception as e:
        flash(f'Error loading email schedule: {str(e)}', 'error')
        return redirect(url_for('email_schedules'))


@app.route('/email-schedules/<int:schedule_id>/delete', methods=['POST'])
@login_required_auth0
def delete_email_schedule(schedule_id):
    """Delete email schedule - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        # Remove from APScheduler first
        from email_scheduler import email_scheduler
        print(f"Email schedule {schedule_id} deleted (Cloud Scheduler mode)")
        
        # Delete from database
        response = get_supabase().table('email_schedules').delete().eq('id', schedule_id).execute()
        
        if response.data:
            flash('Email schedule deleted successfully!', 'success')
        else:
            flash('Error deleting email schedule.', 'error')
            
    except Exception as e:
        flash(f'Error deleting email schedule: {str(e)}', 'error')
    
    return redirect(url_for('email_schedules'))


@app.route('/email-schedules/<int:schedule_id>/toggle', methods=['POST'])
@login_required_auth0
def toggle_email_schedule(schedule_id):
    """Toggle email schedule active status - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    try:
        # Get current schedule
        schedule_response = get_supabase().table('email_schedules').select('*').eq('id', schedule_id).execute()
        if not schedule_response.data:
            return jsonify({'success': False, 'message': 'Schedule not found'})
        
        schedule = schedule_response.data[0]
        new_status = not schedule['is_active']
        
        # Update database
        response = get_supabase().table('email_schedules').update({'is_active': new_status}).eq('id', schedule_id).execute()
        
        if response.data:
            # Schedule status updated in database - Cloud Scheduler will handle execution
            if new_status:
                print(f"Email schedule {schedule_id} activated (Cloud Scheduler mode)")
            else:
                print(f"Email schedule {schedule_id} deactivated (Cloud Scheduler mode)")
            
            return jsonify({'success': True, 'is_active': new_status})
        else:
            return jsonify({'success': False, 'message': 'Error updating schedule'})
            
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/email-schedules/<int:schedule_id>/test', methods=['POST'])
@login_required_auth0
def test_email_schedule(schedule_id):
    """Test email schedule execution - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    try:
        from email_scheduler import email_scheduler
        result = email_scheduler.test_schedule(schedule_id)
        return jsonify(result)
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/email-schedules/reload', methods=['POST'])
@login_required_auth0
def reload_email_schedules():
    """Reload all email schedules - admin only"""
    current_user = get_current_user()
    if current_user['role'] != 'admin':
        return jsonify({'success': False, 'message': 'Access denied'})
    
    try:
        from email_scheduler import email_scheduler
        print("Email schedules reloaded (Cloud Scheduler mode)")
        return jsonify({'success': True, 'message': 'All schedules reloaded successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# Initialize email scheduler when the app is created (works for both direct execution and WSGI)
def initialize_email_scheduler():
    """Initialize the email scheduler - called when app starts"""
    try:
        from email_scheduler import email_scheduler
        print("Email scheduler initialized successfully (Cloud Scheduler mode)")
    except Exception as e:
        print(f"Error initializing email scheduler: {e}")

# Initialize email scheduler immediately
initialize_email_scheduler()

# Cloud Scheduler endpoint for triggering email schedules
@app.route('/cron/run-schedules', methods=['POST'])
def cron_run_schedules():
    """
    Endpoint for Cloud Scheduler to trigger email schedule execution
    This checks all active schedules and runs any that are due
    """
    try:
        # Verify the request is from Cloud Scheduler
        secret = request.headers.get('X-Cron-Secret')
        expected_secret = os.environ.get('CRON_SECRET')
        
        if not expected_secret or secret != expected_secret:
            print("Unauthorized cron request - missing or invalid secret")
            return jsonify({"message": "Unauthorized"}), 401
        
        print("Cloud Scheduler triggered email schedule check")
        
        # Import and execute all active schedules
        from email_scheduler import email_scheduler
        result = email_scheduler.execute_all_active_schedules()
        
        return jsonify({
            "message": "Email schedules triggered successfully",
            "schedules_executed": result.get('executed', 0),
            "schedules_skipped": result.get('skipped', 0)
        }), 200
        
    except Exception as e:
        print(f"Error triggering email schedules via cron: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"message": f"Error triggering email schedules: {e}"}), 500

# Manual trigger endpoint for testing
@app.route('/admin/test-email-schedules', methods=['POST'])
@login_required_auth0
def test_email_schedules():
    """
    Manual trigger endpoint for testing email schedules
    Requires admin authentication
    """
    try:
        current_user = get_current_user()
        if not current_user or current_user.get('role') != 'admin':
            return jsonify({"message": "Admin access required"}), 403
        
        print(f"Manual email schedule test triggered by {current_user.get('email')}")
        
        # Import and execute all active schedules
        from email_scheduler import email_scheduler
        result = email_scheduler.execute_all_active_schedules()
        
        return jsonify({
            "message": "Email schedules test completed",
            "schedules_executed": result.get('executed', 0),
            "schedules_skipped": result.get('skipped', 0),
            "triggered_by": current_user.get('email')
        }), 200
        
    except Exception as e:
        print(f"Error in manual email schedule test: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"message": f"Error testing email schedules: {e}"}), 500

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5001)))


