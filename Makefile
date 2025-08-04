.PHONY: reload-alloy

app:
	python ./app/app.py postgres_backup.conf

reload-alloy:
	@echo "Reloading Alloy configuration..."
	@echo "Validating Alloy configuration..."

	@alloy validate config.alloy
	@if [ $$? -ne 0 ]; then \
		echo "Alloy configuration validation failed. Please fix the errors and try again."; \
		exit 1; \
	fi

	sudo cp config.alloy /opt/homebrew/etc/alloy/config.alloy
	curl -X POST http://localhost:12345/-/reload

rebuild:
	@docker-compose down -v
	@docker-compose up -d

init-db:
	@PGPASSWORD=postgres psql -h localhost -U postgres -p 5432 -d credit -f app/init-db.sql