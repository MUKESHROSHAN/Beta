#!/bin/bash
# production_db_backup.sh — Automates daily backups of PostgreSQL container

BACKUP_DIR="/var/www/questforge/backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/db_backup_${TIMESTAMP}.sql.gz"
LOG_FILE="${BACKUP_DIR}/backup.log"

# Ensure backup directory exists
mkdir -p "${BACKUP_DIR}"

echo "[$(date)] Starting PostgreSQL Backup..." >> "${LOG_FILE}"

# Execute pg_dump on the container and gzip compress the output
docker exec -t job_automation_postgres pg_dump -U postgres job_automation_db | gzip > "${BACKUP_FILE}"

# Check execution status
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo "[$(date)] Backup completed successfully: ${BACKUP_FILE}" >> "${LOG_FILE}"
    
    # Prune backups older than 7 days to preserve disk space
    find "${BACKUP_DIR}" -name "db_backup_*.sql.gz" -mtime +7 -delete
    echo "[$(date)] Pruned backup files older than 7 days." >> "${LOG_FILE}"
else
    echo "[$(date)] ERROR: Backup execution failed!" >> "${LOG_FILE}"
    exit 1
fi
