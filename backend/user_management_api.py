"""
User Management API for ATM Dashboard
Provides CRUD operations, password management, session handling, and audit logging
"""

from fastapi import FastAPI, HTTPException, Depends, Request, status
# Import specific status codes to avoid Pylance issues
HTTP_200_OK = 200
HTTP_201_CREATED = 201
HTTP_400_BAD_REQUEST = 400
HTTP_401_UNAUTHORIZED = 401
HTTP_403_FORBIDDEN = 403
HTTP_404_NOT_FOUND = 404
HTTP_422_UNPROCESSABLE_ENTITY = 422
HTTP_423_LOCKED = 423
HTTP_500_INTERNAL_SERVER_ERROR = 500
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, Dict, Any
from datetime import datetime, timedelta, timezone
import bcrypt
import secrets
import jwt
import uuid
import json
from enum import Enum
import logging
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv
import os
import pytz
import hashlib
import re
from slowapi import Limiter
from slowapi.util import get_remote_address
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

# Load environment variables
# Get the directory where this script is located
script_dir = os.path.dirname(os.path.abspath(__file__))
env_path = os.path.join(script_dir, '.env')

# Load .env file from the backend directory
load_dotenv(env_path)

# Rate limiting setup
limiter = Limiter(key_func=get_remote_address)

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Cleanup scheduler
cleanup_scheduler = AsyncIOScheduler()

async def periodic_cleanup():
    """Periodic cleanup of expired sessions and tokens"""
    try:
        sessions_cleaned = cleanup_expired_sessions()
        tokens_cleaned = cleanup_old_password_reset_tokens()
        
        if sessions_cleaned > 0 or tokens_cleaned > 0:
            logger.info(f"Cleanup completed: {sessions_cleaned} sessions, {tokens_cleaned} tokens")
    except Exception as e:
        logger.error(f"Error during periodic cleanup: {e}")

# Initialize on startup
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    initialize_default_users()
    
    # Start cleanup scheduler
    try:
        cleanup_scheduler.add_job(
            periodic_cleanup,
            CronTrigger(hour=2, minute=0),  # Run daily at 2 AM
            id="cleanup_expired_data",
            replace_existing=True
        )
        cleanup_scheduler.start()
        logger.info("Cleanup scheduler started successfully")
    except Exception as e:
        logger.error(f"Failed to start cleanup scheduler: {e}")
    
    # Start session scheduler (if available)
    try:
        from session_scheduler import session_scheduler
        session_scheduler.start()
        logger.info("Session scheduler started successfully")
    except ImportError:
        logger.info("Session scheduler module not found, using built-in cleanup only")
    except Exception as e:
        logger.error(f"Failed to start session scheduler: {e}")
    
    yield
    
    # Shutdown
    try:
        cleanup_scheduler.shutdown()
        logger.info("Cleanup scheduler stopped")
    except Exception as e:
        logger.error(f"Error stopping cleanup scheduler: {e}")
    
    try:
        from session_scheduler import session_scheduler
        session_scheduler.stop()
        logger.info("Session scheduler stopped")
    except Exception as e:
        logger.error(f"Error stopping session scheduler: {e}")

# Initialize app with lifespan
app = FastAPI(title="User Management API", version="1.0.0", lifespan=lifespan)
app.state.limiter = limiter
# Note: Exception handler will be added after app initialization

# Add CORS middleware with security headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv('CORS_ORIGINS', 'http://localhost:3000').split(','),
    allow_credentials=os.getenv('CORS_ALLOW_CREDENTIALS', 'true').lower() == 'true',
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Add security headers middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

security = HTTPBearer()

# Configuration from environment variables
SECRET_KEY = os.getenv('JWT_SECRET_KEY')
if not SECRET_KEY:
    raise ValueError("JWT_SECRET_KEY environment variable is required")
assert SECRET_KEY is not None  # Type checker hint

ALGORITHM = os.getenv('JWT_ALGORITHM', 'HS256')
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv('ACCESS_TOKEN_EXPIRE_MINUTES', '30'))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv('REFRESH_TOKEN_EXPIRE_DAYS', '30'))
MAX_FAILED_ATTEMPTS = int(os.getenv('MAX_FAILED_ATTEMPTS', '5'))
ACCOUNT_LOCKOUT_MINUTES = int(os.getenv('ACCOUNT_LOCKOUT_MINUTES', '15'))

# Password reset configuration
PASSWORD_RESET_TOKEN_EXPIRE_HOURS = int(os.getenv('PASSWORD_RESET_TOKEN_EXPIRE_HOURS', '24'))
PASSWORD_RESET_SECRET = os.getenv('PASSWORD_RESET_SECRET')
if not PASSWORD_RESET_SECRET:
    raise ValueError("PASSWORD_RESET_SECRET environment variable is required")
assert PASSWORD_RESET_SECRET is not None  # Type checker hint

# Timezone configuration
TIMEZONE_STR = os.getenv('TIMEZONE', 'Asia/Dili')
DILI_TIMEZONE = pytz.timezone(TIMEZONE_STR)

# Session management configuration
SESSION_TIMEOUT_WARNING_MINUTES = int(os.getenv('SESSION_TIMEOUT_WARNING_MINUTES', '5'))
AUTO_LOGOUT_DILI_TIME = os.getenv('AUTO_LOGOUT_DILI_TIME', '00:00')
REMEMBER_ME_DAYS = int(os.getenv('REMEMBER_ME_DAYS', '30'))

# PostgreSQL configuration from environment variables
POSTGRES_CONFIG = {
    "host": os.getenv('DB_HOST'),
    "port": int(os.getenv('DB_PORT', '5432')),
    "database": os.getenv('DB_NAME'),
    "user": os.getenv('DB_USER'),
    "password": os.getenv('DB_PASSWORD'),
    "sslmode": os.getenv('DB_SSLMODE', 'require'),
    "connect_timeout": 30,
    "keepalives_idle": 600,
    "keepalives_interval": 30,
    "keepalives_count": 3
}

# Validate required database environment variables
required_db_vars = ['DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD']
missing_vars = [var for var in required_db_vars if not os.getenv(var)]
if missing_vars:
    raise ValueError(f"Missing required database environment variables: {', '.join(missing_vars)}")

# Enums
class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"

class AuditAction(str, Enum):
    CREATE_USER = "create_user"
    UPDATE_USER = "update_user"
    DELETE_USER = "delete_user"
    LOGIN = "login"
    LOGOUT = "logout"
    PASSWORD_CHANGE = "password_change"
    ACCOUNT_LOCK = "account_lock"
    ACCOUNT_UNLOCK = "account_unlock"
    PASSWORD_RESET_REQUEST = "password_reset_request"
    PASSWORD_RESET_COMPLETE = "password_reset_complete"

# Pydantic Models
class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    role: UserRole = UserRole.VIEWER
    is_active: bool = True

class UserCreate(UserBase):
    password: str = Field(..., min_length=8, max_length=128)
    
    @field_validator('password')
    @classmethod
    def validate_password_strength(cls, v):
        """Validate password strength requirements"""
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters long')
        if not re.search(r'[A-Z]', v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not re.search(r'[a-z]', v):
            raise ValueError('Password must contain at least one lowercase letter')
        if not re.search(r'\d', v):
            raise ValueError('Password must contain at least one number')
        if not re.search(r'[!@#$%^&*()_+\-=\[\]{};:\'"\\|,.<>\?]', v):
            raise ValueError('Password must contain at least one special character')
        return v

class UserUpdate(BaseModel):
    username: Optional[str] = Field(None, min_length=3, max_length=50)
    email: Optional[EmailStr] = None
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None

class PasswordUpdate(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=128)
    
    @field_validator('new_password')
    @classmethod
    def validate_password_strength(cls, v):
        """Validate password strength requirements"""
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters long')
        if not re.search(r'[A-Z]', v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not re.search(r'[a-z]', v):
            raise ValueError('Password must contain at least one lowercase letter')
        if not re.search(r'\d', v):
            raise ValueError('Password must contain at least one number')
        if not re.search(r'[!@#$%^&*()_+\-=\[\]{};:\'"\\|,.<>\?]', v):
            raise ValueError('Password must contain at least one special character')
        return v

class UserLogin(BaseModel):
    username: str
    password: str
    remember_me: bool = False  # Added remember me functionality

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)
    
    @field_validator('new_password')
    @classmethod
    def validate_password_strength(cls, v):
        """Validate password strength requirements"""
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters long')
        if not re.search(r'[A-Z]', v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not re.search(r'[a-z]', v):
            raise ValueError('Password must contain at least one lowercase letter')
        if not re.search(r'\d', v):
            raise ValueError('Password must contain at least one number')
        if not re.search(r'[!@#$%^&*()_+\-=\[\]{};:\'"\\|,.<>\?]', v):
            raise ValueError('Password must contain at least one special character')
        return v

    def validate_passwords_match(self):
        """Validate that passwords match"""
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return True

class UserResponse(UserBase):
    id: str
    password_changed_at: datetime
    failed_login_attempts: int
    account_locked_until: Optional[datetime]
    last_login_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str]

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int

class AuditLogResponse(BaseModel):
    id: str
    user_id: Optional[str]
    action: str
    entity_type: str
    entity_id: Optional[str]
    old_values: Optional[Dict[str, Any]]
    new_values: Optional[Dict[str, Any]]
    ip_address: Optional[str]
    user_agent: Optional[str]
    performed_by: Optional[str]
    performed_by_username: Optional[str]
    target_username: Optional[str]
    created_at: datetime

# Security Validation Functions
def validate_environment_variables():
    """Validate that all required environment variables are set"""
    logger.info("Validating environment variables...")
    
    # Check for weak secrets in production
    environment = os.getenv('ENVIRONMENT', 'development').lower()
    
    if environment == 'production':
        # Validate JWT secret strength in production
        if not SECRET_KEY or len(SECRET_KEY) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production")
        
        if "change-in-production" in SECRET_KEY.lower():
            raise ValueError("Default JWT_SECRET_KEY detected in production environment")
        
        if not PASSWORD_RESET_SECRET or len(PASSWORD_RESET_SECRET) < 32:
            raise ValueError("PASSWORD_RESET_SECRET must be at least 32 characters in production")
        
        if "change-in-production" in PASSWORD_RESET_SECRET.lower():
            raise ValueError("Default PASSWORD_RESET_SECRET detected in production environment")
    
    # Validate CORS origins
    cors_origins = os.getenv('CORS_ORIGINS', '').split(',')
    if environment == 'production' and 'http://localhost:3000' in cors_origins:
        logger.warning("localhost is allowed in CORS origins in production environment")
    
    logger.info("Environment validation completed successfully")

def get_secure_config_summary():
    """Return a summary of configuration (for logging, without sensitive data)"""
    return {
        "environment": os.getenv('ENVIRONMENT', 'development'),
        "debug": os.getenv('DEBUG', 'false').lower() == 'true',
        "database_host": POSTGRES_CONFIG.get('host', 'not_set')[:10] + '...',  # Only show first 10 chars
        "cors_origins_count": len(os.getenv('CORS_ORIGINS', '').split(',')),
        "timezone": TIMEZONE_STR,
        "jwt_algorithm": ALGORITHM,
        "token_expire_minutes": ACCESS_TOKEN_EXPIRE_MINUTES,
    }

# Validate environment on module load
try:
    validate_environment_variables()
    logger.info(f"Application configuration: {get_secure_config_summary()}")
except Exception as e:
    logger.error(f"Environment validation failed: {e}")
    # In production, you might want to exit here
    # sys.exit(1)

# Database helper functions
def get_db_connection():
    """Get PostgreSQL database connection"""
    try:
        conn = psycopg2.connect(**POSTGRES_CONFIG, cursor_factory=RealDictCursor)
        return conn
    except psycopg2.Error as e:
        logger.error(f"Database connection error: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed"
        )

def execute_query(query: str, params: Optional[tuple] = None, fetch: Optional[str] = None):
    """Execute database query with proper error handling"""
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cursor:
                # Log query for security audit (without sensitive params)
                logger.debug(f"Executing query: {query[:100]}...")
                cursor.execute(query, params or ())
                
                if fetch == "one":
                    return cursor.fetchone()
                elif fetch == "all":
                    return cursor.fetchall()
                else:
                    conn.commit()
                    return cursor.rowcount
    except psycopg2.Error as e:
        logger.error(f"Database query error: {str(e)[:200]}...")  # Limit error message length
        # Don't expose internal database errors to client
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database operation failed"
        )
    except Exception as e:
        logger.error(f"Unexpected database error: {str(e)[:200]}...")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred"
        )

# Utility Functions
def hash_password(password: str) -> str:
    """Hash a password using bcrypt"""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    return hashed.decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against its hash"""
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, str(SECRET_KEY), algorithm=ALGORITHM)
    return encoded_jwt

def create_refresh_token() -> str:
    """Create a secure refresh token"""
    return secrets.token_urlsafe(32)

def create_password_reset_token(user_id: str, email: str) -> str:
    """Create a secure password reset token"""
    # Create payload with user info and expiration
    payload = {
        "user_id": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=PASSWORD_RESET_TOKEN_EXPIRE_HOURS),
        "type": "password_reset"
    }
    
    # Create token with different secret for password resets
    token = jwt.encode(payload, str(PASSWORD_RESET_SECRET), algorithm=ALGORITHM)
    return token

def verify_password_reset_token(token: str) -> Optional[Dict[str, str]]:
    """Verify and decode password reset token"""
    try:
        payload = jwt.decode(token, str(PASSWORD_RESET_SECRET), algorithms=[ALGORITHM])
        
        # Verify token type
        if payload.get("type") != "password_reset":
            return None
            
        return {
            "user_id": payload.get("user_id"),
            "email": payload.get("email")
        }
    except jwt.PyJWTError:
        return None

def get_client_ip(request: Request) -> str:
    """Get client IP address"""
    return request.client.host if request.client else "unknown"

def sanitize_input(value: str, max_length: int = 255) -> str:
    """Sanitize user input to prevent injection attacks"""
    if not value:
        return ""
    
    # Remove or escape potentially dangerous characters
    value = str(value)[:max_length]
    
    # Remove SQL injection patterns
    dangerous_patterns = [
        r"[;'\"]",  # SQL injection characters
        r"--",      # SQL comments
        r"/\*.*?\*/",  # SQL block comments
        r"\b(SELECT|INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|EXEC|UNION)\b",  # SQL keywords
    ]
    
    for pattern in dangerous_patterns:
        value = re.sub(pattern, "", value, flags=re.IGNORECASE)
    
    return value.strip()

def validate_uuid(uuid_string: str) -> bool:
    """Validate UUID format"""
    try:
        uuid.UUID(uuid_string, version=4)
        return True
    except ValueError:
        return False

def safe_get_user_by_id(user_id: str) -> Optional[dict]:
    """Safely get user by ID with validation"""
    if not validate_uuid(user_id):
        return None
    
    query = "SELECT * FROM users WHERE id = %s AND is_deleted = false"
    return execute_query(query, (user_id,), fetch="one")

def safe_get_user_by_username(username: str) -> Optional[dict]:
    """Safely get user by username with validation"""
    if not username or len(username) > 50:
        return None
    
    # Sanitize username
    username = sanitize_input(username, 50)
    if not username:
        return None
    
    query = "SELECT * FROM users WHERE username = %s AND is_deleted = false"
    return execute_query(query, (username,), fetch="one")

def get_dili_time() -> datetime:
    """Get current time in Dili timezone"""
    return datetime.now(DILI_TIMEZONE)

def get_next_midnight_dili() -> datetime:
    """Get next midnight in Dili timezone"""
    now_dili = get_dili_time()
    next_midnight = now_dili.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return next_midnight

def should_auto_logout(user_last_activity: datetime) -> bool:
    """Check if user should be automatically logged out based on Dili midnight rule"""
    if not user_last_activity:
        return False
    
    # Convert last activity to Dili timezone
    if user_last_activity.tzinfo is None:
        user_last_activity = pytz.utc.localize(user_last_activity)
    
    last_activity_dili = user_last_activity.astimezone(DILI_TIMEZONE)
    current_dili = get_dili_time()
    
    # If it's past midnight and last activity was before midnight, logout
    last_activity_date = last_activity_dili.date()
    current_date = current_dili.date()
    
    if current_date > last_activity_date:
        return True
    
    return False

def update_session_activity(user_id: str, session_token: str) -> None:
    """Update last accessed time for session"""
    try:
        query = """
            UPDATE user_sessions 
            SET last_accessed_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND session_token = %s AND is_active = true
        """
        execute_query(query, (user_id, session_token))
    except Exception as e:
        logger.error(f"Failed to update session activity: {e}")

def cleanup_expired_sessions() -> int:
    """Clean up expired sessions and return number of cleaned sessions"""
    try:
        query = """
            UPDATE user_sessions 
            SET is_active = false
            WHERE expires_at < CURRENT_TIMESTAMP AND is_active = true
        """
        return execute_query(query) or 0
    except Exception as e:
        logger.error(f"Failed to cleanup expired sessions: {e}")
        return 0

def cleanup_old_password_reset_tokens() -> int:
    """Clean up expired password reset tokens and return number of cleaned tokens"""
    try:
        query = """
            DELETE FROM password_reset_tokens 
            WHERE expires_at < CURRENT_TIMESTAMP OR is_used = true
        """
        return execute_query(query) or 0
    except Exception as e:
        logger.error(f"Failed to cleanup old password reset tokens: {e}")
        return 0

def validate_session_security(user_id: str, session_token: str, request: Request) -> bool:
    """Validate session security including IP and user agent consistency"""
    try:
        query = """
            SELECT ip_address, user_agent, created_at, last_accessed_at
            FROM user_sessions 
            WHERE user_id = %s AND session_token = %s AND is_active = true
        """
        session = execute_query(query, (user_id, session_token), fetch="one")
        
        if not session:
            return False
        
        current_ip = get_client_ip(request)
        current_user_agent = request.headers.get("user-agent", "")
        
        # Check for IP address changes (optional security check)
        # In production, you might want to make this configurable
        if session["ip_address"] != current_ip:
            logger.warning(f"IP address change detected for user {user_id}: {session['ip_address']} -> {current_ip}")
            # For now, allow but log. In high security environments, might want to invalidate session
        
        # Check for user agent changes
        if session["user_agent"] != current_user_agent:
            logger.warning(f"User agent change detected for user {user_id}")
            # For now, allow but log
        
        # Check session age (additional security measure)
        session_age = datetime.now(timezone.utc) - session["created_at"].replace(tzinfo=timezone.utc)
        max_session_age = timedelta(days=30)  # Configurable
        
        if session_age > max_session_age:
            logger.warning(f"Session too old for user {user_id}, forcing refresh")
            return False
            
        return True
    except Exception as e:
        logger.error(f"Failed to validate session security: {e}")
        return False

def store_password_reset_token(user_id: str, token: str, email: str) -> None:
    """Store password reset token in database"""
    try:
        # First, invalidate any existing password reset tokens for this user
        invalidate_query = """
            UPDATE password_reset_tokens 
            SET is_used = true, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = %s AND is_used = false AND expires_at > CURRENT_TIMESTAMP
        """
        execute_query(invalidate_query, (user_id,))
        
        # Insert new password reset token
        insert_query = """
            INSERT INTO password_reset_tokens (
                id, user_id, token_hash, email, expires_at, is_used, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        
        token_id = str(uuid.uuid4())
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        expires_at = datetime.now(timezone.utc) + timedelta(hours=PASSWORD_RESET_TOKEN_EXPIRE_HOURS)
        now = datetime.now(timezone.utc)
        
        execute_query(insert_query, (
            token_id, user_id, token_hash, email, expires_at, False, now, now
        ))
        
        logger.info(f"Password reset token stored for user {user_id}")
        
    except Exception as e:
        logger.error(f"Failed to store password reset token: {e}")
        raise

def verify_password_reset_token_db(token: str) -> Optional[Dict[str, Any]]:
    """Verify password reset token against database"""
    try:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        
        query = """
            SELECT prt.*, u.username, u.email as user_email
            FROM password_reset_tokens prt
            JOIN users u ON prt.user_id = u.id
            WHERE prt.token_hash = %s 
                AND prt.is_used = false 
                AND prt.expires_at > CURRENT_TIMESTAMP
                AND u.is_deleted = false
        """
        
        result = execute_query(query, (token_hash,), fetch="one")
        
        if result:
            return dict(result)
        return None
        
    except Exception as e:
        logger.error(f"Failed to verify password reset token: {e}")
        return None

def mark_password_reset_token_used(token: str) -> None:
    """Mark password reset token as used"""
    try:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        
        query = """
            UPDATE password_reset_tokens 
            SET is_used = true, updated_at = CURRENT_TIMESTAMP
            WHERE token_hash = %s AND is_used = false
        """
        
        execute_query(query, (token_hash,))
        logger.info("Password reset token marked as used")
        
    except Exception as e:
        logger.error(f"Failed to mark password reset token as used: {e}")

async def send_password_reset_email(email: str, username: str, reset_token: str, request: Request) -> bool:
    """Send password reset email using Mailjet"""
    try:
        # Import email service
        from email_service import email_service
        
        # Get the base URL for email links (used by email service)
        base_url = f"{request.url.scheme}://{request.url.netloc}"
        logger.debug(f"Using base URL for password reset: {base_url}")
        
        # For frontend integration, use frontend URL
        # You may want to configure this in environment variables
        frontend_base_url = os.getenv('FRONTEND_BASE_URL', 'http://localhost:3000')
        reset_link = f"{frontend_base_url}/auth/reset-password?token={reset_token}"
        
        # Send email using the email service
        return await email_service.send_password_reset_email(email, username, reset_link)
        
    except Exception as e:
        logger.error(f"Failed to send password reset email: {e}")
        return False

def log_audit_action(
    action: AuditAction,
    user_id: Optional[str] = None,
    entity_type: str = "user",
    entity_id: Optional[str] = None,
    old_values: Optional[Dict] = None,
    new_values: Optional[Dict] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    performed_by: Optional[str] = None
):
    """Log an audit action to database"""
    try:
        query = """
            INSERT INTO user_audit_log (
                user_id, action, entity_type, entity_id, old_values, new_values,
                ip_address, user_agent, performed_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        params = (
            user_id,
            action.value,
            entity_type,
            entity_id,
            json.dumps(old_values) if old_values else None,
            json.dumps(new_values) if new_values else None,
            ip_address,
            user_agent,
            performed_by
        )
        execute_query(query, params)
        logger.info(f"Audit log: {action.value} by user {performed_by} on {entity_type} {entity_id}")
    except Exception as e:
        logger.error(f"Failed to log audit action: {e}")
        # Don't raise exception as audit logging failure shouldn't break the main operation

async def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Get current authenticated user from database with enhanced security validation"""
    try:
        token = credentials.credentials
        payload = jwt.decode(token, str(SECRET_KEY), algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Validate user ID format
    if not validate_uuid(user_id):
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID format",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Get user from database
    user = safe_get_user_by_id(user_id)
    
    if user is None:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Check if user is still active
    if not user.get("is_active"):
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="User account is disabled",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Check if session is still active in database
    session_query = """
        SELECT id, expires_at FROM user_sessions 
        WHERE session_token = %s AND user_id = %s AND is_active = true
        AND expires_at > CURRENT_TIMESTAMP
    """
    active_session = execute_query(session_query, (token, user_id), fetch="one")
    
    if active_session is None:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Enhanced session security validation if request is available
    if request and not validate_session_security(user_id, token, request):
        # Invalidate suspicious session
        invalidate_query = """
            UPDATE user_sessions 
            SET is_active = false
            WHERE session_token = %s AND user_id = %s
        """
        execute_query(invalidate_query, (token, user_id))
        
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Session security validation failed",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Update session activity
    if request:
        update_session_activity(user_id, token)
    
    return dict(user)

# API Endpoints

@app.post("/auth/login", response_model=TokenResponse)
@limiter.limit("5/minute")
async def login(request: Request, user_login: UserLogin):
    """Authenticate user and return tokens"""
    # Find user by username with sanitization
    username = sanitize_input(user_login.username, 50)
    if not username:
        raise HTTPException(
            status_code=HTTP_400_BAD_REQUEST,
            detail="Invalid username format"
        )
    
    user = safe_get_user_by_username(username)
    
    if not user:
        log_audit_action(
            AuditAction.LOGIN,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            new_values={"username": user_login.username, "result": "user_not_found"}
        )
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
    
    user_dict = dict(user)
    user_id = str(user_dict["id"])
    
    # Check if account is locked
    if user_dict.get("account_locked_until") and user_dict["account_locked_until"] > datetime.now(timezone.utc):
        raise HTTPException(
            status_code=HTTP_423_LOCKED,
            detail=f"Account locked until {user_dict['account_locked_until']}"
        )
    
    # Verify password
    if not verify_password(user_login.password, user_dict["password_hash"]):
        # Increment failed attempts
        failed_attempts = user_dict.get("failed_login_attempts", 0) + 1
        
        if failed_attempts >= MAX_FAILED_ATTEMPTS:
            # Lock account
            lock_until = datetime.now(timezone.utc) + timedelta(minutes=ACCOUNT_LOCKOUT_MINUTES)
            query = """
                UPDATE users 
                SET failed_login_attempts = %s, account_locked_until = %s, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
            """
            execute_query(query, (failed_attempts, lock_until, user_id))
            log_audit_action(AuditAction.ACCOUNT_LOCK, user_id=user_id, performed_by="system")
        else:
            # Update failed attempts
            query = """
                UPDATE users 
                SET failed_login_attempts = %s, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
            """
            execute_query(query, (failed_attempts, user_id))
        
        log_audit_action(
            AuditAction.LOGIN,
            user_id=user_id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            new_values={"result": "invalid_password", "failed_attempts": failed_attempts}
        )
        
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
    
    # Reset failed attempts on successful login
    query = """
        UPDATE users 
        SET failed_login_attempts = 0, account_locked_until = NULL, 
            last_login_at = CURRENT_TIMESTAMP, last_login_ip = %s,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = %s
    """
    execute_query(query, (get_client_ip(request), user_id))
    
    # Create tokens with extended expiration for "Remember Me"
    if user_login.remember_me:
        access_token_expires = timedelta(days=REMEMBER_ME_DAYS)
        refresh_token_expires = timedelta(days=REMEMBER_ME_DAYS * 2)
    else:
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        refresh_token_expires = timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    
    access_token = create_access_token(
        data={
            "sub": user_id, 
            "username": user_dict["username"], 
            "role": user_dict["role"],
            "remember_me": user_login.remember_me
        },
        expires_delta=access_token_expires
    )
    refresh_token = create_refresh_token()
    
    # Store session with enhanced tracking
    session_query = """
        INSERT INTO user_sessions (
            user_id, session_token, refresh_token, expires_at, 
            ip_address, user_agent, is_active, remember_me, last_accessed_at
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    session_expires_at = datetime.now(timezone.utc) + refresh_token_expires
    session_params = (
        user_id,
        access_token,
        refresh_token,
        session_expires_at,
        get_client_ip(request),
        request.headers.get("user-agent"),
        True,
        user_login.remember_me,
        datetime.now(timezone.utc)  # last_accessed_at
    )
    execute_query(session_query, session_params)
    
    log_audit_action(
        AuditAction.LOGIN,
        user_id=user_id,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        new_values={"result": "success"}
    )
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )

@app.post("/auth/logout")
async def logout(request: Request, current_user: dict = Depends(get_current_user)):
    """Logout user and invalidate session"""
    try:
        user_id = current_user["id"]
        
        # Get the token from the Authorization header
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            
            # Deactivate session in database
            query = """
                UPDATE user_sessions 
                SET is_active = false
                WHERE user_id = %s AND session_token = %s AND is_active = true
            """
            execute_query(query, (user_id, token))
            
            # Log the logout action
            log_audit_action(
                AuditAction.LOGOUT,
                user_id=user_id,
                ip_address=get_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                new_values={"result": "success"}
            )
            
            logger.info(f"User {current_user['username']} logged out successfully")
            return {"message": "Logout successful"}
        else:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="No valid authentication token provided"
            )
            
    except Exception as e:
        logger.error(f"Logout error: {str(e)}")
        # Even if there's an error, we should still return success
        # since the client will clear the token anyway
        return {"message": "Logout completed"}

@app.get("/users/{user_id}/sessions")
async def get_user_sessions(
    user_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Get active sessions for a user"""
    # Only allow users to view their own sessions or admins to view any
    if current_user["id"] != user_id and current_user["role"] not in ["admin", "super_admin"]:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Not authorized to view these sessions"
        )
    
    query = """
        SELECT session_token, ip_address, user_agent, created_at, 
               last_accessed_at, expires_at, is_active
        FROM user_sessions 
        WHERE user_id = %s AND is_active = true
        ORDER BY last_accessed_at DESC
    """
    sessions = execute_query(query, (user_id,), fetch="all")
    
    return {"sessions": [dict(session) for session in sessions] if sessions else []}

@app.delete("/sessions/{session_token}")
async def revoke_session(
    session_token: str,
    current_user: dict = Depends(get_current_user)
):
    """Revoke a specific session"""
    user_id = current_user["id"]
    
    try:
        # First check if the session exists and belongs to the user
        check_query = """
            SELECT id FROM user_sessions 
            WHERE session_token = %s AND user_id = %s AND is_active = true
        """
        existing_session = execute_query(check_query, (session_token, user_id), fetch="one")
        
        if not existing_session:
            raise HTTPException(
                status_code=HTTP_404_NOT_FOUND,
                detail="Session not found or already inactive"
            )
        
        # Deactivate the session
        update_query = """
            UPDATE user_sessions 
            SET is_active = false, updated_at = %s
            WHERE session_token = %s AND user_id = %s AND is_active = true
        """
        rows_affected = execute_query(update_query, (datetime.now(timezone.utc), session_token, user_id))
        
        if rows_affected and rows_affected > 0:
            log_audit_action(
                AuditAction.LOGOUT,
                user_id=user_id,
                new_values={"action": "session_revoked", "session_token": session_token[:20] + "..."}
            )
            return {"message": "Session revoked successfully"}
        else:
            raise HTTPException(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to revoke session"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error revoking session: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to revoke session"
        )

@app.post("/auth/refresh-session")
async def refresh_session(request: Request, current_user: dict = Depends(get_current_user)):
    """Refresh user session and update activity"""
    try:
        user_id = current_user["id"]
        
        # Get the current token
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            
            # Update session activity
            update_session_activity(user_id, token)
            
            # Check if user should be auto-logged out due to midnight rule
            query = """
                SELECT last_accessed_at FROM user_sessions 
                WHERE user_id = %s AND session_token = %s AND is_active = true
            """
            session_data = execute_query(query, (user_id, token), fetch="one")
            
            if session_data and should_auto_logout(session_data["last_accessed_at"]):
                # Force logout due to midnight rule
                logout_query = """
                    UPDATE user_sessions 
                    SET is_active = false, updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = %s AND session_token = %s
                """
                execute_query(logout_query, (user_id, token))
                
                log_audit_action(
                    AuditAction.LOGOUT,
                    user_id=user_id,
                    new_values={"reason": "auto_logout_midnight_dili"}
                )
                
                raise HTTPException(
                    status_code=HTTP_401_UNAUTHORIZED,
                    detail="Session expired due to automatic midnight logout"
                )
            
            # Calculate time until next midnight in Dili
            next_midnight = get_next_midnight_dili()
            current_time = get_dili_time()
            time_until_midnight = (next_midnight - current_time).total_seconds()
            
            # Calculate time until token expiration
            payload = jwt.decode(token, str(SECRET_KEY), algorithms=[ALGORITHM])
            token_exp = datetime.fromtimestamp(payload['exp'], tz=timezone.utc)
            time_until_exp = (token_exp - datetime.now(timezone.utc)).total_seconds()
            
            return {
                "message": "Session refreshed",
                "time_until_midnight_seconds": int(time_until_midnight),
                "time_until_token_expiry_seconds": int(max(0, time_until_exp)),
                "dili_time": current_time.isoformat(),
                "next_midnight_dili": next_midnight.isoformat(),
                "should_warn_expiry": time_until_exp <= (SESSION_TIMEOUT_WARNING_MINUTES * 60)
            }
        else:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="No valid authentication token provided"
            )
            
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    except Exception as e:
        logger.error(f"Session refresh error: {str(e)}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to refresh session"
        )

# ==================== PASSWORD RESET ENDPOINTS ====================

@app.post("/auth/forgot-password")
@limiter.limit("3/hour")
async def forgot_password(
    request: Request,
    forgot_request: ForgotPasswordRequest
):
    """Initiate password reset process"""
    try:
        # Find user by email
        query = """
            SELECT id, username, email, first_name, last_name, is_active 
            FROM users 
            WHERE email = %s AND is_deleted = false
        """
        user = execute_query(query, (forgot_request.email,), fetch="one")
        
        # Always return success message for security (don't reveal if user exists)
        success_message = {
            "message": "If a user with that email exists, a password reset email has been sent."
        }
        
        if not user:
            # Log the attempt for security monitoring
            log_audit_action(
                AuditAction.PASSWORD_RESET_REQUEST,
                ip_address=get_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                new_values={
                    "email": forgot_request.email,
                    "result": "user_not_found"
                }
            )
            return success_message
        
        user_dict = dict(user)
        
        # Check if user account is active
        if not user_dict["is_active"]:
            log_audit_action(
                AuditAction.PASSWORD_RESET_REQUEST,
                user_id=user_dict["id"],
                ip_address=get_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                new_values={
                    "username": user_dict["username"],
                    "email": forgot_request.email,
                    "result": "account_inactive"
                }
            )
            return success_message
        
        # Generate password reset token
        reset_token = create_password_reset_token(user_dict["id"], user_dict["email"])
        
        # Store token in database
        store_password_reset_token(user_dict["id"], reset_token, user_dict["email"])
        
        # Send password reset email
        email_sent = await send_password_reset_email(
            user_dict["email"], 
            user_dict["username"], 
            reset_token,
            request
        )
        
        if email_sent:
            # Log successful password reset request
            log_audit_action(
                AuditAction.PASSWORD_RESET_REQUEST,
                user_id=user_dict["id"],
                ip_address=get_client_ip(request),
                user_agent=request.headers.get("user-agent"),
                new_values={
                    "username": user_dict["username"],
                    "email": forgot_request.email,
                    "result": "success"
                }
            )
            
            logger.info(f"Password reset email sent to {user_dict['email']} for user {user_dict['username']}")
        else:
            logger.error(f"Failed to send password reset email to {user_dict['email']}")
        
        return success_message
        
    except Exception as e:
        logger.error(f"Password reset request error: {str(e)}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process password reset request"
        )

@app.post("/auth/reset-password")
@limiter.limit("5/hour")
async def reset_password(
    request: Request,
    reset_request: ResetPasswordRequest
):
    """Complete password reset process"""
    try:
        # Validate that passwords match
        if reset_request.new_password != reset_request.confirm_password:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Passwords do not match"
            )
        
        # Verify the reset token
        token_data = verify_password_reset_token_db(reset_request.token)
        
        if not token_data:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Invalid or expired reset token"
            )
        
        user_id = token_data["user_id"]
        username = token_data["username"]
        
        # Hash the new password
        new_password_hash = hash_password(reset_request.new_password)
        now = datetime.now(timezone.utc)
        
        # Update user password
        update_query = """
            UPDATE users 
            SET password_hash = %s, 
                password_changed_at = %s,
                failed_login_attempts = 0,
                account_locked_until = NULL,
                updated_at = %s
            WHERE id = %s AND is_deleted = false
        """
        
        rows_affected = execute_query(update_query, (new_password_hash, now, now, user_id))
        
        if rows_affected == 0:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Unable to reset password - user not found"
            )
        
        # Mark the reset token as used
        mark_password_reset_token_used(reset_request.token)
        
        # Invalidate all existing sessions for this user
        invalidate_sessions_query = """
            UPDATE user_sessions 
            SET is_active = false
            WHERE user_id = %s AND is_active = true
        """
        execute_query(invalidate_sessions_query, (user_id,))
        
        # Log the successful password reset
        log_audit_action(
            AuditAction.PASSWORD_RESET_COMPLETE,
            user_id=user_id,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            new_values={
                "username": username,
                "result": "success"
            }
        )
        
        logger.info(f"Password reset completed successfully for user {username}")
        
        return {
            "message": "Password reset successful. You can now log in with your new password."
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Password reset completion error: {str(e)}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to reset password"
        )

@app.get("/auth/verify-reset-token/{token}")
async def verify_reset_token(token: str):
    """Verify if a password reset token is valid"""
    try:
        token_data = verify_password_reset_token_db(token)
        
        if not token_data:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Invalid or expired reset token"
            )
        
        return {
            "valid": True,
            "username": token_data["username"],
            "email": token_data["user_email"]
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Token verification error: {str(e)}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to verify reset token"
        )

# ==================== USER CRUD OPERATIONS ====================

@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Get a specific user"""
    # Validate user ID format
    if not validate_uuid(user_id):
        raise HTTPException(
            status_code=HTTP_400_BAD_REQUEST,
            detail="Invalid user ID format"
        )
    
    # Check permissions
    if current_user.get("role") not in ["admin", "super_admin"] and current_user.get("id") != user_id:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view this user"
        )
    
    query = "SELECT * FROM users WHERE id = %s AND is_deleted = false"
    user = execute_query(query, (user_id,), fetch="one")
    
    if not user:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    return UserResponse(**dict(user))

@app.get("/users")
async def get_users(
    page: int = 1,
    limit: int = 10,
    search: Optional[str] = None,
    role: Optional[str] = None,
    status: Optional[str] = None,
    current_user: dict = Depends(get_current_user)
):
    """Get paginated list of users with optional filtering"""
    
    # Check permissions for viewing users
    if current_user.get("role") not in ["admin", "super_admin", "operator"]:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view users"
        )
    
    # Validate pagination parameters
    if page < 1:
        page = 1
    if limit < 1 or limit > 100:
        limit = 10
    
    # Build the WHERE clause
    where_conditions = ["is_deleted = false"]
    params = []
    
    # Add search filter
    if search and search.strip():
        search_term = f"%{search.strip()}%"
        where_conditions.append(
            "(username ILIKE %s OR email ILIKE %s OR first_name ILIKE %s OR last_name ILIKE %s)"
        )
        params.extend([search_term, search_term, search_term, search_term])
    
    # Add role filter
    if role and role.strip():
        where_conditions.append("role = %s")
        params.append(role.strip())
    
    # Add status filter
    if status and status.strip():
        if status.strip().lower() == "active":
            where_conditions.append("is_active = true")
        elif status.strip().lower() == "inactive":
            where_conditions.append("is_active = false")
    
    where_clause = " AND ".join(where_conditions)
    
    # Count total users
    count_query = f"SELECT COUNT(*) FROM users WHERE {where_clause}"
    total_result = execute_query(count_query, tuple(params), fetch="one")
    total = total_result['count'] if total_result else 0
    
    # Calculate pagination
    offset = (page - 1) * limit
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    # Get users with pagination
    users_query = f"""
        SELECT * FROM users 
        WHERE {where_clause}
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
    """
    users_params = params + [limit, offset]
    users_result = execute_query(users_query, tuple(users_params), fetch="all")
    
    # Convert to response format
    users = []
    if users_result:
        for user_data in users_result:
            user_dict = dict(user_data)
            users.append(UserResponse(**user_dict))
    
    return {
        "users": users,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages
    }

# ==================== USER CRUD OPERATIONS ====================

@app.post("/users", response_model=UserResponse, status_code=HTTP_201_CREATED)
@limiter.limit("10/hour")
async def create_user(
    request: Request,
    user_data: UserCreate,
    current_user: dict = Depends(get_current_user)
):
    """Create a new user (admin/super_admin only)"""
    
    # Check permissions
    if current_user.get("role") not in ["admin", "super_admin"]:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to create users"
        )
    
    try:
        # Sanitize and validate username
        username = sanitize_input(user_data.username, 50)
        if not username or len(username) < 3:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Username must be at least 3 characters and contain valid characters"
            )
        
        # Check if username already exists
        check_query = "SELECT id FROM users WHERE username = %s AND is_deleted = false"
        existing_user = execute_query(check_query, (username,), fetch="one")
        if existing_user:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Username already exists"
            )
        
        # Validate email format (already validated by EmailStr but double-check)
        email = str(user_data.email).lower().strip()
        if not email or len(email) > 255:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Invalid email format"
            )
        
        # Check if email already exists
        check_email_query = "SELECT id FROM users WHERE email = %s AND is_deleted = false"
        existing_email = execute_query(check_email_query, (email,), fetch="one")
        if existing_email:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Email already exists"
            )
        
        # Create new user
        user_id = str(uuid.uuid4())
        password_hash = hash_password(user_data.password)
        now = datetime.now(timezone.utc)
        
        insert_query = """
            INSERT INTO users (
                id, username, email, password_hash, first_name, last_name,
                phone, role, is_active, is_deleted, password_changed_at,
                failed_login_attempts, created_at, updated_at, created_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        
        params = (
            user_id,
            username,
            email,
            password_hash,
            sanitize_input(user_data.first_name, 100),
            sanitize_input(user_data.last_name, 100),
            sanitize_input(user_data.phone, 20) if user_data.phone else None,
            user_data.role,
            user_data.is_active,
            False,  # is_deleted
            now,    # password_changed_at
            0,      # failed_login_attempts
            now,    # created_at
            now,    # updated_at
            current_user.get("id")  # created_by
        )
        
        execute_query(insert_query, params)
        
        # Log the action
        log_audit_action(
            AuditAction.CREATE_USER,
            user_id=current_user.get("id"),
            entity_id=user_id,
            new_values={
                "username": user_data.username,
                "email": user_data.email,
                "role": user_data.role,
                "is_active": user_data.is_active
            },
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            performed_by=current_user.get("username")
        )
        
        # Get the created user
        get_query = "SELECT * FROM users WHERE id = %s"
        user = execute_query(get_query, (user_id,), fetch="one")
        
        logger.info(f"User created successfully: {user_data.username} by {current_user.get('username')}")
        return UserResponse(**dict(user))
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to create user: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create user"
        )

@app.put("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    user_data: UserUpdate,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """Update user information"""
    
    # Check if user exists
    user_query = "SELECT * FROM users WHERE id = %s AND is_deleted = false"
    user = execute_query(user_query, (user_id,), fetch="one")
    if not user:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Permission checks
    current_user_role = current_user.get("role")
    target_user_role = user["role"]
    
    # Users can update their own basic info (except role and is_active)
    is_self_update = current_user.get("id") == user_id
    is_admin = current_user_role in ["admin", "super_admin"]
    
    if not (is_self_update or is_admin):
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to update this user"
        )
    
    # Restrict what regular users can update about themselves
    if is_self_update and not is_admin:
        # Users can only update their basic info, not role or active status
        if user_data.role is not None or user_data.is_active is not None:
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail="Cannot change role or active status"
            )
    
    # Super admin restrictions
    if target_user_role == "super_admin" and current_user_role != "super_admin":
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Only super admins can modify super admin accounts"
        )
    
    try:
        # Build update query dynamically
        update_fields = []
        params = []
        old_values = {}
        new_values = {}
        
        # Check each field and add to update if provided
        for field, value in user_data.model_dump(exclude_unset=True).items():
            if value is not None:
                # Check for username uniqueness
                if field == "username" and value != user["username"]:
                    check_query = "SELECT id FROM users WHERE username = %s AND is_deleted = false AND id != %s"
                    existing = execute_query(check_query, (value, user_id), fetch="one")
                    if existing:
                        raise HTTPException(
                            status_code=HTTP_400_BAD_REQUEST,
                            detail="Username already exists"
                        )
                
                # Check for email uniqueness
                if field == "email" and value != user["email"]:
                    check_query = "SELECT id FROM users WHERE email = %s AND is_deleted = false AND id != %s"
                    existing = execute_query(check_query, (value, user_id), fetch="one")
                    if existing:
                        raise HTTPException(
                            status_code=HTTP_400_BAD_REQUEST,
                            detail="Email already exists"
                        )
                
                update_fields.append(f"{field} = %s")
                params.append(value)
                old_values[field] = user[field]
                new_values[field] = value
        
        if not update_fields:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="No fields to update"
            )
        
        # Add updated_at
        update_fields.append("updated_at = %s")
        params.append(datetime.now(timezone.utc))
        params.append(user_id)
        
        update_query = f"""
            UPDATE users 
            SET {', '.join(update_fields)}
            WHERE id = %s
        """
        
        execute_query(update_query, tuple(params))
        
        # Log the action
        log_audit_action(
            AuditAction.UPDATE_USER,
            user_id=current_user.get("id"),
            entity_id=user_id,
            old_values=old_values,
            new_values=new_values,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            performed_by=current_user.get("username")
        )
        
        # Get updated user
        updated_user = execute_query(user_query, (user_id,), fetch="one")
        
        logger.info(f"User updated successfully: {user['username']} by {current_user.get('username')}")
        return UserResponse(**dict(updated_user))
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update user: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update user"
        )

@app.delete("/users/{user_id}")
async def delete_user(
    user_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """Soft delete a user (admin/super_admin only)"""
    
    # Check permissions
    if current_user.get("role") not in ["admin", "super_admin"]:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to delete users"
        )
    
    # Check if user exists
    user_query = "SELECT * FROM users WHERE id = %s AND is_deleted = false"
    user = execute_query(user_query, (user_id,), fetch="one")
    if not user:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Prevent self-deletion
    if current_user.get("id") == user_id:
        raise HTTPException(
            status_code=HTTP_400_BAD_REQUEST,
            detail="Cannot delete your own account"
        )
    
    # Super admin protection
    if user["role"] == "super_admin" and current_user.get("role") != "super_admin":
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Only super admins can delete super admin accounts"
        )
    
    try:
        # Soft delete the user
        now = datetime.now(timezone.utc)
        delete_query = """
            UPDATE users 
            SET is_deleted = true, is_active = false, updated_at = %s
            WHERE id = %s
        """
        execute_query(delete_query, (now, user_id))
        
        # Invalidate all sessions for this user
        invalidate_query = "UPDATE user_sessions SET is_active = false WHERE user_id = %s"
        execute_query(invalidate_query, (user_id,))
        
        # Log the action
        log_audit_action(
            AuditAction.DELETE_USER,
            user_id=current_user.get("id"),
            entity_id=user_id,
            old_values={"username": user["username"], "is_deleted": False},
            new_values={"is_deleted": True},
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            performed_by=current_user.get("username")
        )
        
        logger.info(f"User deleted successfully: {user['username']} by {current_user.get('username')}")
        return {"message": "User deleted successfully"}
        
    except Exception as e:
        logger.error(f"Failed to delete user: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete user"
        )

@app.put("/users/{user_id}/password")
async def change_password(
    user_id: str,
    password_data: PasswordUpdate,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """Change user password"""
    
    # Check if user exists
    user_query = "SELECT * FROM users WHERE id = %s AND is_deleted = false"
    user = execute_query(user_query, (user_id,), fetch="one")
    if not user:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    # Permission checks
    is_self_update = current_user.get("id") == user_id
    is_admin = current_user.get("role") in ["admin", "super_admin"]
    
    if not (is_self_update or is_admin):
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to change this user's password"
        )
    
    # For self-updates, verify current password
    if is_self_update:
        if not verify_password(password_data.current_password, user["password_hash"]):
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect"
            )
    
    # Super admin protection
    if user["role"] == "super_admin" and current_user.get("role") != "super_admin":
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Only super admins can change super admin passwords"
        )
    
    try:
        # Hash new password
        new_password_hash = hash_password(password_data.new_password)
        now = datetime.now(timezone.utc)
        
        # Update password
        update_query = """
            UPDATE users 
            SET password_hash = %s, password_changed_at = %s, 
                failed_login_attempts = 0, account_locked_until = NULL,
                updated_at = %s
            WHERE id = %s
        """
        execute_query(update_query, (new_password_hash, now, now, user_id))
        
        # Invalidate all other sessions for this user (except current one if self-update)
        if is_self_update:
            # Keep current session active, invalidate others
            current_session_token = request.headers.get("authorization", "").replace("Bearer ", "")
            invalidate_query = """
                UPDATE user_sessions 
                SET is_active = false 
                WHERE user_id = %s AND session_token != %s
            """
            execute_query(invalidate_query, (user_id, current_session_token))
        else:
            # Invalidate all sessions for user
            invalidate_query = "UPDATE user_sessions SET is_active = false WHERE user_id = %s"
            execute_query(invalidate_query, (user_id,))
        
        # Log the action
        log_audit_action(
            AuditAction.PASSWORD_CHANGE,
            user_id=current_user.get("id"),
            entity_id=user_id,
            new_values={"password_changed": True},
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            performed_by=current_user.get("username")
        )
        
        logger.info(f"Password changed successfully for user: {user['username']} by {current_user.get('username')}")
        return {"message": "Password changed successfully"}
        
    except Exception as e:
        logger.error(f"Failed to change password: {e}")
        raise HTTPException(
            status_code=HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to change password"
        )

# ==================== AUDIT LOG OPERATIONS ====================

@app.get("/audit-log")
async def get_audit_log(
    page: int = 1,
    limit: int = 50,
    action: Optional[str] = None,
    user_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: dict = Depends(get_current_user)
):
    """Get paginated audit log entries (admin/super_admin only)"""
    
    # Check permissions - only admin and super_admin can view audit logs
    if current_user.get("role") not in ["admin", "super_admin"]:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view audit logs"
        )
    
    # Validate pagination parameters
    if page < 1:
        page = 1
    if limit < 1 or limit > 100:
        limit = 50
    
    # Build the WHERE clause
    where_conditions = []
    params = []
    
    # Add action filter
    if action and action.strip():
        where_conditions.append("action = %s")
        params.append(action.strip())
    
    # Add user filter
    if user_id and user_id.strip():
        where_conditions.append("user_id = %s")
        params.append(user_id.strip())
    
    # Add date range filters
    if start_date:
        try:
            start_dt = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            where_conditions.append("created_at >= %s")
            params.append(start_dt)
        except ValueError:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Invalid start_date format. Use ISO format (YYYY-MM-DDTHH:MM:SS)"
            )
    
    if end_date:
        try:
            end_dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            where_conditions.append("created_at <= %s")
            params.append(end_dt)
        except ValueError:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Invalid end_date format. Use ISO format (YYYY-MM-DDTHH:MM:SS)"
            )
    
    where_clause = " AND ".join(where_conditions) if where_conditions else "1=1"
    
    # Count total entries
    count_query = f"SELECT COUNT(*) FROM user_audit_log WHERE {where_clause}"
    total_result = execute_query(count_query, tuple(params), fetch="one")
    total = total_result['count'] if total_result else 0
    
    # Calculate pagination
    offset = (page - 1) * limit
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    # Get audit log entries with user information
    audit_query = f"""
        SELECT 
            ual.id,
            ual.user_id,
            ual.action,
            ual.entity_type,
            ual.entity_id,
            ual.old_values,
            ual.new_values,
            ual.ip_address,
            ual.user_agent,
            ual.performed_by,
            ual.created_at,
            u.username as performed_by_username,
            target_user.username as target_username
        FROM user_audit_log ual
        LEFT JOIN users u ON ual.performed_by = u.id
        LEFT JOIN users target_user ON ual.user_id = target_user.id
        WHERE {where_clause}
        ORDER BY ual.created_at DESC
        LIMIT %s OFFSET %s
    """
    audit_params = params + [limit, offset]
    audit_result = execute_query(audit_query, tuple(audit_params), fetch="all")
    
    # Convert to response format
    audit_logs = []
    if audit_result:
        for log_data in audit_result:
            log_dict = dict(log_data)
            # Parse JSON fields
            if log_dict.get('old_values'):
                try:
                    log_dict['old_values'] = json.loads(log_dict['old_values'])
                except (json.JSONDecodeError, TypeError):
                    log_dict['old_values'] = None
            
            if log_dict.get('new_values'):
                try:
                    log_dict['new_values'] = json.loads(log_dict['new_values'])
                except (json.JSONDecodeError, TypeError):
                    log_dict['new_values'] = None
            
            audit_logs.append(AuditLogResponse(**log_dict))
    
    return {
        "audit_logs": audit_logs,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "filters_applied": {
            "action": action,
            "user_id": user_id,
            "start_date": start_date,
            "end_date": end_date
        }
    }

# Initialize with default admin user
def initialize_default_users():
    """Create default admin user and required tables if they don't exist"""
    try:
        # Create password_reset_tokens table if it doesn't exist
        create_table_query = """
            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash VARCHAR(255) NOT NULL,
                email VARCHAR(255) NOT NULL,
                expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
                is_used BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
            )
        """
        execute_query(create_table_query)
        
        # Create index on token_hash for faster lookups
        index_query = """
            CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_hash 
            ON password_reset_tokens(token_hash) 
            WHERE is_used = false
        """
        execute_query(index_query)
        
        # Create index on user_id for faster cleanup
        user_index_query = """
            CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_user_id 
            ON password_reset_tokens(user_id)
        """
        execute_query(user_index_query)
        
        logger.info("Password reset tokens table initialized successfully")
        
        # Check if any admin user exists
        query = "SELECT COUNT(*) FROM users WHERE role IN ('super_admin', 'admin') AND is_deleted = false"
        result = execute_query(query, fetch="one")
        
        if result["count"] > 0:
            logger.info("Admin user already exists - skipping initialization")
            return
        
        # Create default admin user
        admin_id = str(uuid.uuid4())
        password_hash = hash_password("admin123")  # Change this in production!
        
        insert_query = """
            INSERT INTO users (
                id, username, email, password_hash, first_name, last_name,
                role, is_active, is_deleted, password_changed_at, 
                failed_login_attempts, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        
        now = datetime.now(timezone.utc)
        params = (
            admin_id,
            "admin",
            "admin@atm-dashboard.com",
            password_hash,
            "System",
            "Administrator",
            "super_admin",
            True,
            False,
            now,
            0,
            now,
            now
        )
        
        execute_query(insert_query, params)
        
        # Log the creation
        log_audit_action(
            AuditAction.CREATE_USER,
            user_id=admin_id,
            entity_id=admin_id,
            new_values={"username": "admin", "role": "super_admin"},
            performed_by="system"
        )
        
        logger.info("Default admin user created: username=admin, password=admin123")
        logger.warning("⚠️  SECURITY WARNING: Change the default admin password after first login!")
        
    except Exception as e:
        logger.error(f"Failed to initialize default admin user: {e}")
        # Don't raise exception as this shouldn't prevent the API from starting

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
