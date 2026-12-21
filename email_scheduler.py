"""
Email Scheduler for Braces on College - Cloud Scheduler Version
Replaces APScheduler with database-driven scheduling for Cloud Run compatibility
"""

import os
import json
import ssl
import urllib3
from datetime import datetime, timedelta
import pytz
from supabase import create_client
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from dotenv import load_dotenv

# Disable SSL warnings for development
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

load_dotenv()

class EmailScheduler:
    def __init__(self):
        """Initialize email scheduler without APScheduler"""
        self.supabase = create_client(
            os.environ.get("SUPABASE_URL"),
            os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        )
        
        # Initialize SendGrid client with SSL fix for macOS (same as working send reminder)
        # Fix SSL certificate issue on macOS for local development
        if hasattr(ssl, '_create_unverified_context'):
            ssl._create_default_https_context = ssl._create_unverified_context
        
        self.sendgrid_client = SendGridAPIClient(api_key=os.environ.get("SENDGRID_API_KEY"))
        self.sender_email = os.environ.get("FROM_EMAIL")
        
        # EST timezone for schedule checking
        self.est_tz = pytz.timezone('US/Eastern')
        
        print("EmailScheduler initialized (Cloud Scheduler mode)")
    
    def load_active_schedules(self):
        """Load all active schedules from database"""
        try:
            response = self.supabase.table('email_schedules').select('*').eq('is_active', True).execute()
            return response.data
        except Exception as e:
            print(f"Error loading active schedules: {e}")
            return []
    
    def should_schedule_run_now(self, schedule_config, last_run_time=None):
        """
        Check if a schedule should run now based on its configuration
        Returns True if the schedule should execute
        """
        try:
            trigger_type = schedule_config.get('trigger_type')
            now_est = datetime.now(self.est_tz)
            
            if trigger_type == 'cron':
                # Parse cron schedule
                target_hour = schedule_config.get('hour', '*')
                target_minute = schedule_config.get('minute', '*')
                target_day = schedule_config.get('day', '*')
                target_month = schedule_config.get('month', '*')
                target_weekday = schedule_config.get('day_of_week', '*')
                
                print(f"Cron schedule check:")
                print(f"  Target: hour={target_hour}, minute={target_minute}, day={target_day}, month={target_month}, weekday={target_weekday}")
                print(f"  Current: hour={now_est.hour}, minute={now_est.minute}, day={now_est.day}, month={now_est.month}, weekday={now_est.weekday()}")
                
                # Check if current time matches cron pattern
                # For minute matching, check if we're within the target minute (not exact second)
                hour_match = (target_hour == '*' or int(target_hour) == now_est.hour)
                minute_match = (target_minute == '*' or int(target_minute) == now_est.minute)
                day_match = (target_day == '*' or int(target_day) == now_est.day)
                month_match = (target_month == '*' or int(target_month) == now_est.month)
                
                # Handle weekday matching (convert Auth0 weekday to Python weekday)
                weekday_match = True
                if target_weekday != '*':
                    # Convert Auth0 weekday (0=Sunday) to Python weekday (0=Monday)
                    auth0_weekday = int(target_weekday)
                    python_weekday = (auth0_weekday + 6) % 7  # Convert Sunday=0 to Monday=0
                    weekday_match = (python_weekday == now_est.weekday())
                    print(f"  Weekday conversion: Auth0={auth0_weekday} -> Python={python_weekday}, match={weekday_match}")
                
                print(f"  Matches: hour={hour_match}, minute={minute_match}, day={day_match}, month={month_match}, weekday={weekday_match}")
                
                # Check if we've already run in the last 5 minutes (prevent duplicate runs)
                # This accounts for Cloud Scheduler running every 5 minutes
                if last_run_time:
                    last_run_est = last_run_time.astimezone(self.est_tz)
                    time_since_last_run = (now_est - last_run_est).total_seconds()
                    if time_since_last_run < 300:  # Less than 5 minutes
                        print(f"  Already ran {time_since_last_run:.1f} seconds ago at {last_run_est}")
                        return False  # Already ran recently
                
                result = hour_match and minute_match and day_match and month_match and weekday_match
                print(f"  Final result: {result}")
                return result
                
            elif trigger_type == 'interval':
                # For interval schedules, check if enough time has passed
                if not last_run_time:
                    return True  # First run
                
                interval_hours = schedule_config.get('hours', 0)
                interval_minutes = schedule_config.get('minutes', 0)
                interval_days = schedule_config.get('days', 0)
                
                # Calculate next run time
                next_run = last_run_time + timedelta(
                    days=interval_days,
                    hours=interval_hours,
                    minutes=interval_minutes
                )
                
                return now_est >= next_run
                
            elif trigger_type == 'date':
                # Check if current time matches specific date
                run_date = schedule_config.get('run_date')
                if run_date:
                    try:
                        target_datetime = datetime.fromisoformat(run_date.replace('Z', '+00:00'))
                        target_datetime_est = target_datetime.astimezone(self.est_tz)
                        
                        # Allow 5 minute window for execution
                        time_diff = abs((now_est - target_datetime_est).total_seconds())
                        return time_diff < 300  # 5 minutes
                    except:
                        return False
            
            return False
            
        except Exception as e:
            print(f"Error checking schedule timing: {e}")
            return False
    
    def execute_all_active_schedules(self):
        """
        Execute all active schedules that are due to run now
        This is called by Cloud Scheduler every 5 minutes
        """
        try:
            schedules = self.load_active_schedules()
            executed_count = 0
            skipped_count = 0
            
            print(f"Checking {len(schedules)} active schedules for execution")
            
            for schedule in schedules:
                schedule_id = schedule['id']
                schedule_name = schedule['name']
                schedule_config = schedule['schedule_config']
                
                # Get last run time for this schedule
                last_run_time = self.get_last_run_time(schedule_id)
                
                # Debug logging
                now_est = datetime.now(self.est_tz)
                print(f"Checking schedule: {schedule_name} (ID: {schedule_id})")
                print(f"Current EST time: {now_est}")
                print(f"Schedule config: {schedule_config}")
                print(f"Last run time: {last_run_time}")
                
                # Check if this schedule should run now
                should_run = self.should_schedule_run_now(schedule_config, last_run_time)
                print(f"Should run: {should_run}")
                
                if should_run:
                    print(f"Executing schedule: {schedule_name} (ID: {schedule_id})")
                    self.execute_email_schedule(schedule)
                    executed_count += 1
                else:
                    print(f"Skipping schedule: {schedule_name} (ID: {schedule_id}) - not due to run")
                    skipped_count += 1
            
            print(f"Schedule execution complete: {executed_count} executed, {skipped_count} skipped")
            return {'executed': executed_count, 'skipped': skipped_count}
            
        except Exception as e:
            print(f"Error executing active schedules: {e}")
            import traceback
            traceback.print_exc()
            return {'executed': 0, 'skipped': 0, 'error': str(e)}
    
    def get_last_run_time(self, schedule_id):
        """Get the last execution time for a schedule"""
        try:
            response = self.supabase.table('email_schedule_logs').select('execution_time').eq('schedule_id', schedule_id).order('execution_time', desc=True).limit(1).execute()
            
            if response.data:
                return datetime.fromisoformat(response.data[0]['execution_time'].replace('Z', '+00:00'))
            return None
            
        except Exception as e:
            print(f"Error getting last run time: {e}")
            return None
    
    def execute_email_schedule(self, schedule):
        """Execute a specific email schedule"""
        try:
            schedule_id = schedule['id']
            schedule_type = schedule['schedule_type']
            
            # Get recipients based on schedule type
            if schedule_type == 'appointment_reminder':
                recipients = self._get_appointment_reminder_recipients(schedule['schedule_config'])
            else:
                recipients = self._get_custom_recipients(schedule['schedule_config'])
            
            if not recipients:
                print(f"No recipients found for schedule {schedule_id}")
                self._log_execution(schedule_id, 0, 0, "No recipients found", "success")
                return
            
            # Send emails to all recipients
            emails_sent = 0
            emails_failed = 0
            error_log = ""
            
            for recipient in recipients:
                try:
                    success = self._send_email(schedule, recipient)
                    if success:
                        emails_sent += 1
                    else:
                        emails_failed += 1
                except Exception as e:
                    emails_failed += 1
                    error_log += f"Error sending to {recipient.get('email', 'unknown')}: {str(e)}\n"
            
            # Determine status
            if emails_failed == 0:
                status = "success"
            elif emails_sent > 0:
                status = "partial"
            else:
                status = "failed"
            
            # Log execution
            self._log_execution(schedule_id, emails_sent, emails_failed, error_log, status)
            
            print(f"Email schedule {schedule_id} completed: {emails_sent} sent, {emails_failed} failed")
            
        except Exception as e:
            print(f"Error executing email schedule: {e}")
            import traceback
            traceback.print_exc()
            self._log_execution(schedule['id'], 0, 0, str(e), "failed")
    
    def _get_appointment_reminder_recipients(self, schedule_config):
        """Get recipients for appointment reminder emails"""
        try:
            days_ahead = schedule_config.get('days_ahead', 7)
            target_date = datetime.now(self.est_tz).date() + timedelta(days=days_ahead)
            
            # Query appointments for the target date (using date range since appointment_date includes time)
            start_datetime = target_date.isoformat() + 'T00:00:00+00:00'
            end_datetime = target_date.isoformat() + 'T23:59:59+00:00'
            
            response = self.supabase.table('appointments').select(
                'id, appointment_date, patients(first_name, last_name, email)'
            ).gte('appointment_date', start_datetime).lte('appointment_date', end_datetime).eq('status', 'scheduled').execute()
            
            recipients = []
            for appointment in response.data:
                patient = appointment.get('patients')
                if patient and patient.get('email'):
                    # Extract time from appointment_date (which contains both date and time)
                    appointment_datetime = appointment['appointment_date']
                    appointment_time = appointment_datetime.split('T')[1].split('+')[0] if 'T' in appointment_datetime else '00:00:00'
                    
                    recipients.append({
                        'appointment_id': appointment['id'],
                        'appointment_date': appointment['appointment_date'],
                        'appointment_time': appointment_time,
                        'first_name': patient['first_name'],
                        'last_name': patient['last_name'],
                        'email': patient['email']
                    })
            
            return recipients
            
        except Exception as e:
            print(f"Error getting appointment reminder recipients: {e}")
            return []
    
    def _get_custom_recipients(self, schedule_config):
        """Get recipients for custom email schedules"""
        try:
            # For now, return empty list - can be extended for custom recipient logic
            return []
        except Exception as e:
            print(f"Error getting custom recipients: {e}")
            return []
    
    def _send_email(self, schedule, recipient):
        """Send email to a recipient using SendGrid (same approach as working send reminder)"""
        try:
            # Prepare email content with placeholders
            subject = self._replace_placeholders(schedule['email_subject'], recipient)
            content = self._replace_placeholders(schedule['email_content'], recipient)
            
            # Create SendGrid email
            message = Mail(
                from_email=self.sender_email or "noreply@bracesoncollege.com",
                to_emails=recipient['email'],
                subject=subject,
                html_content=content.replace('\n', '<br>')
            )
            
            # Send email using the same SSL fix as the working send reminder
            response = self.sendgrid_client.send(message)
            
            if response.status_code in [200, 201, 202]:
                print(f"Email sent successfully to {recipient['email']}")
                return True
            else:
                print(f"Failed to send email to {recipient['email']}: {response.status_code}")
                return False
                
        except Exception as e:
            print(f"Error sending email to {recipient.get('email', 'unknown')}: {e}")
            return False
    
    def _replace_placeholders(self, text, recipient):
        """Replace placeholders in email content with actual values"""
        try:
            # Format appointment date to show only month, day, year
            appointment_date_formatted = ''
            if recipient.get('appointment_date'):
                try:
                    # Parse the datetime string and format as "Month Day, Year"
                    appointment_datetime = datetime.fromisoformat(recipient['appointment_date'].replace('Z', '+00:00'))
                    appointment_date_formatted = appointment_datetime.strftime('%B %d, %Y')
                except Exception as e:
                    print(f"Error formatting appointment date: {e}")
                    appointment_date_formatted = recipient.get('appointment_date', '')
            
            # Format appointment time to show AM/PM without seconds
            appointment_time_formatted = ''
            if recipient.get('appointment_time'):
                try:
                    # Parse the time string and format as "H:MM AM/PM"
                    time_obj = datetime.strptime(recipient['appointment_time'], '%H:%M:%S').time()
                    appointment_time_formatted = time_obj.strftime('%I:%M %p')
                except Exception as e:
                    print(f"Error formatting appointment time: {e}")
                    appointment_time_formatted = recipient.get('appointment_time', '')
            
            # Common placeholders
            replacements = {
                '{patient_name}': f"{recipient.get('first_name', '')} {recipient.get('last_name', '')}".strip(),
                '{first_name}': recipient.get('first_name', ''),
                '{last_name}': recipient.get('last_name', ''),
                '{email}': recipient.get('email', ''),
                '{appointment_date}': appointment_date_formatted,
                '{appointment_time}': appointment_time_formatted,
            }
            
            # Replace placeholders
            for placeholder, value in replacements.items():
                text = text.replace(placeholder, str(value))
            
            return text
            
        except Exception as e:
            print(f"Error replacing placeholders: {e}")
            return text
    
    def _log_execution(self, schedule_id, emails_sent, emails_failed, error_log, status):
        """Log the execution of an email schedule"""
        try:
            self.supabase.table('email_schedule_logs').insert({
                'schedule_id': schedule_id,
                'execution_time': datetime.now().isoformat(),
                'emails_sent': emails_sent,
                'emails_failed': emails_failed,
                'error_log': error_log,
                'status': status
            }).execute()
            
        except Exception as e:
            print(f"Error logging execution: {e}")
    
    def test_schedule(self, schedule_id):
        """Test a specific schedule by executing it immediately"""
        try:
            response = self.supabase.table('email_schedules').select('*').eq('id', schedule_id).execute()
            
            if not response.data:
                return {'success': False, 'message': 'Schedule not found'}
            
            schedule = response.data[0]
            print(f"Testing schedule: {schedule['name']} (ID: {schedule_id})")
            
            self.execute_email_schedule(schedule)
            return {'success': True, 'message': 'Schedule test completed'}
            
        except Exception as e:
            print(f"Error testing schedule: {e}")
            return {'success': False, 'message': str(e)}

# Create global instance
email_scheduler = EmailScheduler()