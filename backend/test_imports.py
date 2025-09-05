#!/usr/bin/env python3
"""
Quick test script to validate all imports in user_management_api.py
"""

def test_imports():
    """Test all imports from user_management_api.py"""
    try:
        from fastapi import FastAPI, HTTPException, Depends, Request, status
        from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
        from fastapi.middleware.cors import CORSMiddleware
        from contextlib import asynccontextmanager
        from pydantic import BaseModel, EmailStr, Field, validator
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
        from slowapi import Limiter, _rate_limit_exceeded_handler
        from slowapi.util import get_remote_address
        from slowapi.errors import RateLimitExceeded
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from apscheduler.triggers.cron import CronTrigger
        
        print("✅ All imports successful!")
        print(f"✅ FastAPI status codes available: {hasattr(status, 'HTTP_403_FORBIDDEN')}")
        print(f"✅ Status code value: {status.HTTP_403_FORBIDDEN}")
        
        return True
        
    except ImportError as e:
        print(f"❌ Import error: {e}")
        return False
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False

if __name__ == "__main__":
    success = test_imports()
    if success:
        print("\n🎉 All imports are working correctly!")
        print("The Pylance errors are likely IDE configuration issues, not actual code problems.")
    else:
        print("\n⚠️  There are actual import issues that need to be resolved.")