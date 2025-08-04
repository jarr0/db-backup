#!/usr/bin/env python3
"""
PostgreSQL Database Backup Script with JSON Logging
Reads configuration from a config file and creates backups with detailed metrics
"""

import os
import sys
import json
import time
import logging
import subprocess
import configparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class JSONFormatter(logging.Formatter):
    """Custom formatter to output logs in JSON format"""
    
    def format(self, record):
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno
        }
        
        # Add extra fields if they exist
        if hasattr(record, 'database'):
            log_entry['database'] = record.database
        if hasattr(record, 'backup_file'):
            log_entry['backup_file'] = record.backup_file
        if hasattr(record, 'file_size'):
            log_entry['file_size'] = record.file_size
        if hasattr(record, 'duration'):
            log_entry['duration'] = record.duration
        if hasattr(record, 'success'):
            log_entry['success'] = record.success
            
        return json.dumps(log_entry)


class PostgreSQLBackup:
    """PostgreSQL backup manager with JSON logging"""
    
    def __init__(self, config_file: str):
        self.config_file = config_file
        self.config = None
        self.logger = None
        self.summary_logger = None
        self.backup_summary = []
        
        self._load_config()
        self._setup_logging()
    
    def _load_config(self):
        """Load configuration from file"""
        if not os.path.exists(self.config_file):
            print(json.dumps({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": "ERROR",
                "message": f"Configuration file not found: {self.config_file}"
            }))
            sys.exit(1)
        
        self.config = configparser.ConfigParser()
        self.config.read(self.config_file)
        
        # Validate required sections
        required_sections = ['database', 'backup', 'logging']
        for section in required_sections:
            if section not in self.config:
                print(json.dumps({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "ERROR",
                    "message": f"Missing required section in config: {section}"
                }))
                sys.exit(1)
    
    def _setup_logging(self):
        """Setup JSON logging to console and file"""
        # Setup main logger
        self.logger = logging.getLogger('postgres_backup')
        self.logger.setLevel(logging.INFO)
        self.logger.handlers.clear()
        
        # Setup summary logger
        self.summary_logger = logging.getLogger('postgres_backup_summary')
        self.summary_logger.setLevel(logging.INFO)
        self.summary_logger.handlers.clear()
        
        formatter = JSONFormatter()
        
        # Main logger handlers
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        log_file = self.config.get('logging', 'log_file', fallback='./logs/postgres_backup.log')
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        
        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)
        
        # Summary logger handlers (separate file)
        summary_log_file = self.config.get('logging', 'summary_log_file', fallback='./logs/postgres_backup_summary.log')
        summary_log_dir = os.path.dirname(summary_log_file)
        if summary_log_dir:
            os.makedirs(summary_log_dir, exist_ok=True)
        
        summary_file_handler = logging.FileHandler(summary_log_file)
        summary_file_handler.setFormatter(formatter)
        self.summary_logger.addHandler(summary_file_handler)
        
        # Also output summaries to console
        summary_console_handler = logging.StreamHandler(sys.stdout)
        summary_console_handler.setFormatter(formatter)
        self.summary_logger.addHandler(summary_console_handler)
        
        self.logger.info("PostgreSQL backup script initialized", extra={'config_file': self.config_file})
    
    def _get_databases(self) -> List[str]:
        """Get list of databases to backup"""
        databases = []
        
        if self.config.has_option('database', 'databases'):
            # Specific databases listed
            db_list = self.config.get('database', 'databases')
            databases = [db.strip() for db in db_list.split(',')]
        else:
            # Get all databases except system ones
            try:
                cmd = [
                    'psql',
                    '-h', self.config.get('database', 'host', fallback='localhost'),
                    '-p', self.config.get('database', 'port', fallback='5432'),
                    '-U', self.config.get('database', 'username'),
                    '-t', '-c',
                    "SELECT datname FROM pg_database WHERE datistemplate = false AND datname != 'postgres';"
                ]
                
                env = os.environ.copy()
                if self.config.has_option('database', 'password'):
                    env['PGPASSWORD'] = self.config.get('database', 'password')
                
                result = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
                databases = [db.strip() for db in result.stdout.split('\n') if db.strip()]
                
            except subprocess.CalledProcessError as e:
                self.logger.error(f"Failed to get database list: {e}")
                return []
        
        self.logger.info(f"Found {len(databases)} databases to backup", extra={'databases': databases})
        return databases
    
    def _create_backup_filename(self, database: str) -> str:
        """Create backup filename with timestamp"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_dir = self.config.get('backup', 'backup_directory')
        
        # Create backup directory if it doesn't exist
        os.makedirs(backup_dir, exist_ok=True)
        
        filename = f"{database}_{timestamp}.sql"
        if self.config.getboolean('backup', 'compress', fallback=False):
            filename += '.gz'
        
        return os.path.join(backup_dir, filename)
    
    def _get_file_size(self, filepath: str) -> int:
        """Get file size in bytes"""
        try:
            return os.path.getsize(filepath)
        except OSError:
            return 0
    
    def _format_file_size(self, size_bytes: int) -> str:
        """Format file size in human readable format"""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.2f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.2f} PB"
    
    def _backup_database(self, database: str) -> Dict:
        """Backup a single database and return metrics"""
        start_time = time.time()
        backup_file = self._create_backup_filename(database)
        
        self.logger.info(f"Starting backup of database: {database}", 
                        extra={'database': database, 'backup_file': backup_file})
        
        # Build pg_dump command
        cmd = [
            'pg_dump',
            '-h', self.config.get('database', 'host', fallback='localhost'),
            '-p', self.config.get('database', 'port', fallback='5432'),
            '-U', self.config.get('database', 'username'),
            '-f', backup_file,
            '--verbose'
        ]
        
        # Add additional pg_dump options
        if self.config.has_option('backup', 'pg_dump_options'):
            options = self.config.get('backup', 'pg_dump_options').split()
            cmd.extend(options)
        
        # Add compression if enabled
        if self.config.getboolean('backup', 'compress', fallback=False):
            cmd.extend(['-Z', '9'])  # Maximum compression
        
        cmd.append(database)
        
        # Set environment variables
        env = os.environ.copy()
        if self.config.has_option('database', 'password'):
            env['PGPASSWORD'] = self.config.get('database', 'password')
        
        # Execute backup
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
            success = True
            error_message = None
        except subprocess.CalledProcessError as e:
            success = False
            error_message = e.stderr
            self.logger.error(f"Backup failed for database: {database}", 
                            extra={'database': database, 'error': error_message})
        
        end_time = time.time()
        duration = end_time - start_time
        file_size = self._get_file_size(backup_file) if success else 0
        
        # Create backup summary
        summary = {
            'database': database,
            'backup_file': backup_file,
            'success': success,
            'duration_seconds': round(duration, 2),
            'file_size_bytes': file_size,
            'file_size_human': self._format_file_size(file_size),
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'error_message': error_message
        }
        
        # Log backup completion
        if success:
            self.logger.info(f"Backup completed successfully for database: {database}",
                           extra={
                               'database': database,
                               'backup_file': backup_file,
                               'duration': duration,
                               'file_size': file_size,
                               'success': True
                           })
            
            # Log individual backup summary to summary logger
            self.summary_logger.info("Individual backup completed", extra=summary)
        else:
            self.logger.error(f"Backup failed for database: {database}",
                            extra={
                                'database': database,
                                'success': False,
                                'error': error_message
                            })
            
            # Log individual backup failure to summary logger
            self.summary_logger.error("Individual backup failed", extra=summary)
        
        return summary
    
    def _cleanup_old_backups(self):
        """Clean up old backup files if retention is configured"""
        if not self.config.has_option('backup', 'retention_days'):
            return
        
        retention_days = self.config.getint('backup', 'retention_days')
        backup_dir = self.config.get('backup', 'backup_directory')
        
        if retention_days <= 0:
            return
        
        cutoff_time = time.time() - (retention_days * 24 * 60 * 60)
        deleted_files = []
        
        try:
            for filename in os.listdir(backup_dir):
                if filename.endswith('.sql') or filename.endswith('.sql.gz'):
                    filepath = os.path.join(backup_dir, filename)
                    if os.path.getmtime(filepath) < cutoff_time:
                        os.remove(filepath)
                        deleted_files.append(filename)
        
            if deleted_files:
                self.logger.info(f"Cleaned up {len(deleted_files)} old backup files",
                               extra={'deleted_files': deleted_files, 'retention_days': retention_days})
        
        except Exception as e:
            self.logger.error(f"Failed to cleanup old backups: {e}")
    
    def run_backup(self):
        """Run the complete backup process"""
        overall_start_time = time.time()
        
        self.logger.info("Starting PostgreSQL backup process")
        
        # Get databases to backup
        databases = self._get_databases()
        if not databases:
            self.logger.error("No databases found to backup")
            return
        
        # Backup each database
        for database in databases:
            summary = self._backup_database(database)
            self.backup_summary.append(summary)
        
        # Cleanup old backups
        self._cleanup_old_backups()
        
        overall_end_time = time.time()
        overall_duration = overall_end_time - overall_start_time
        
        # Generate final summary
        successful_backups = sum(1 for s in self.backup_summary if s['success'])
        failed_backups = len(self.backup_summary) - successful_backups
        total_size = sum(s['file_size_bytes'] for s in self.backup_summary if s['success'])
        
        final_summary = {
            'total_databases': len(databases),
            'successful_backups': successful_backups,
            'failed_backups': failed_backups,
            'total_duration_seconds': round(overall_duration, 2),
            'total_backup_size_bytes': total_size,
            'total_backup_size_human': self._format_file_size(total_size),
            'backup_details': self.backup_summary
        }
        
        self.logger.info("PostgreSQL backup process completed",
                        extra=final_summary)
        
        # Log final summary to summary logger
        self.summary_logger.info("Backup process final summary", extra=final_summary)
        
        return final_summary


def create_sample_config():
    """Create a sample configuration file"""
    config_content = """[database]
# Database connection settings
host = localhost
port = 5432
username = postgres
password = your_password_here

# Specify databases to backup (comma-separated)
# Leave empty or comment out to backup all non-system databases
databases = mydb1,mydb2,mydb3

[backup]
# Directory to store backup files (use relative or full path)
backup_directory = ./backups

# Enable compression (true/false)
compress = true

# Additional pg_dump options
pg_dump_options = --no-owner --no-privileges

# Retention policy - delete backups older than X days (0 to disable)
retention_days = 30

[logging]
# Log file location (use relative or full path)
log_file = ./logs/postgres_backup.log

# Summary log file location (separate file for metrics/summaries)
summary_log_file = ./logs/postgres_backup_summary.log
"""
    
    with open('postgres_backup.conf', 'w') as f:
        f.write(config_content)
    
    print(json.dumps({
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "level": "INFO",
        "message": "Sample configuration file created: postgres_backup.conf"
    }))


def main():
    """Main function"""
    if len(sys.argv) < 2:
        print(json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "ERROR",
            "message": "Usage: python postgres_backup.py <config_file> [--create-sample-config]"
        }))
        sys.exit(1)
    
    if sys.argv[1] == '--create-sample-config':
        create_sample_config()
        return
    
    config_file = sys.argv[1]
    
    try:
        backup_manager = PostgreSQLBackup(config_file)
        backup_manager.run_backup()
    except Exception as e:
        print(json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "ERROR",
            "message": f"Backup process failed: {str(e)}"
        }))
        sys.exit(1)


if __name__ == "__main__":
    main()