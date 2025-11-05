# scripts/db_bootstrap.py
import os
import time
import logging
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import OperationalError, IntegrityError
from scripts.init_db import Base, Role, User, Student, Subject, Class
from config.settings import settings

logger = logging.getLogger(__name__)

def hash_password_fallback(password: str) -> str:
    """Fallback password hashing when bcrypt is unavailable."""
    import hashlib
    # Simple fallback - not production secure but allows app to start
    return hashlib.sha256(f"fras_salt_{password}".encode()).hexdigest()

def hash_password(password: str) -> str:
    """Hash password with bcrypt if available, fallback otherwise."""
    try:
        import bcrypt
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    except ImportError:
        logger.warning("bcrypt not available, using fallback hash (not production secure)")
        return hash_password_fallback(password)

def create_engine_with_wal(db_url: str, retries: int = 3):
    """Create SQLAlchemy engine with WAL mode and robust settings."""
    for attempt in range(retries):
        try:
            # SQLite-specific connection args for robustness
            connect_args = {
                "timeout": 30,  # busy timeout in seconds
                "check_same_thread": False,
            }
            
            engine = create_engine(
                db_url,
                echo=False,
                future=True,
                connect_args=connect_args,
                pool_pre_ping=True,
                pool_recycle=300
            )
            
            # Test connection and enable WAL mode
            with engine.connect() as conn:
                # Enable WAL mode for better concurrency
                conn.execute(text("PRAGMA journal_mode=WAL"))
                conn.execute(text("PRAGMA synchronous=NORMAL"))
                conn.execute(text("PRAGMA cache_size=10000"))
                conn.execute(text("PRAGMA temp_store=MEMORY"))
                conn.execute(text("PRAGMA busy_timeout=30000"))  # 30 seconds
                conn.commit()
            
            logger.info(f"Database engine created successfully (attempt {attempt + 1})")
            return engine
            
        except OperationalError as e:
            if attempt < retries - 1:
                wait_time = 2 ** attempt  # exponential backoff
                logger.warning(f"Database connection failed (attempt {attempt + 1}), retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
            else:
                logger.error(f"Failed to create database engine after {retries} attempts: {e}")
                raise

def ensure_storage_directory():
    """Ensure storage directory exists."""
    storage_path = Path("storage")
    storage_path.mkdir(exist_ok=True)
    logger.info(f"Storage directory ensured: {storage_path.absolute()}")

def create_tables_with_retry(engine, retries: int = 3):
    """Create all tables with retry logic."""
    for attempt in range(retries):
        try:
            Base.metadata.create_all(engine)
            logger.info("Database tables created successfully")
            return
        except OperationalError as e:
            if attempt < retries - 1:
                wait_time = 2 ** attempt
                logger.warning(f"Table creation failed (attempt {attempt + 1}), retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
            else:
                logger.error(f"Failed to create tables after {retries} attempts: {e}")
                raise

def seed_admin_user(session, retries: int = 3):
    """Seed admin user and roles with retry logic."""
    for attempt in range(retries):
        try:
            # Create roles
            admin_role = session.query(Role).filter_by(name="Admin").first()
            if not admin_role:
                admin_role = Role(name="Admin")
                session.add(admin_role)
                session.flush()  # Get ID without committing
                
            operator_role = session.query(Role).filter_by(name="Operator").first()
            if not operator_role:
                operator_role = Role(name="Operator")
                session.add(operator_role)
                session.flush()

            # Create admin user
            admin_user = session.query(User).filter_by(email="admin@local").first()
            if not admin_user:
                admin_hash = hash_password("Admin@123")
                admin_user = User(
                    email="admin@local",
                    password_hash=admin_hash,
                    role=admin_role
                )
                session.add(admin_user)
                
            session.commit()
            logger.info("Admin user and roles seeded successfully")
            return
            
        except (OperationalError, IntegrityError) as e:
            session.rollback()
            if attempt < retries - 1:
                wait_time = 2 ** attempt
                logger.warning(f"Seeding failed (attempt {attempt + 1}), retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
            else:
                logger.error(f"Failed to seed admin user after {retries} attempts: {e}")
                raise

def seed_demo_data(session, retries: int = 3):
    """Seed demo data with retry logic."""
    for attempt in range(retries):
        try:
            # Demo subject
            subject = session.query(Subject).filter_by(code="AI-101").first()
            if not subject:
                subject = Subject(code="AI-101", name="Introduction to Artificial Intelligence")
                session.add(subject)

            # Demo class
            demo_class = session.query(Class).filter_by(name="MCA-A").first()
            if not demo_class:
                demo_class = Class(name="MCA-A")
                session.add(demo_class)

            session.commit()
            logger.info("Demo data seeded successfully")
            return
            
        except (OperationalError, IntegrityError) as e:
            session.rollback()
            if attempt < retries - 1:
                wait_time = 2 ** attempt
                logger.warning(f"Demo seeding failed (attempt {attempt + 1}), retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
            else:
                logger.error(f"Failed to seed demo data after {retries} attempts: {e}")
                raise

def ensure_database_ready(seed_demo: bool = True) -> bool:
    """
    Robust database bootstrap function.
    
    Args:
        seed_demo: Whether to seed demo data (default: True)
        
    Returns:
        bool: True if database is ready, False if critical failure
    """
    try:
        logger.info("Starting database bootstrap...")
        
        # Ensure storage directory exists
        ensure_storage_directory()
        
        # Create engine with WAL mode and retries
        engine = create_engine_with_wal(settings.DB_URL)
        
        # Create all tables
        create_tables_with_retry(engine)
        
        # Create session
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        session = SessionLocal()
        
        try:
            # Seed admin user (critical)
            seed_admin_user(session)
            
            # Seed demo data (optional)
            if seed_demo:
                try:
                    seed_demo_data(session)
                except Exception as e:
                    logger.warning(f"Demo data seeding failed (non-critical): {e}")
                    
        finally:
            session.close()
            
        logger.info(f"Database bootstrap completed successfully: {settings.DB_URL}")
        return True
        
    except Exception as e:
        logger.error(f"Critical database bootstrap failure: {e}")
        return False

def main():
    """CLI entry point for manual database bootstrap."""
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    success = ensure_database_ready(seed_demo=True)
    if success:
        print(f"[OK] Database bootstrap completed: {settings.DB_URL}")
        print("[OK] Admin user: admin@local / Admin@123")
        print("[OK] Demo data seeded")
    else:
        print("[ERROR] Database bootstrap failed")
        exit(1)

if __name__ == "__main__":
    main()
