web: gunicorn run:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60
release: flask --app run.py db upgrade
