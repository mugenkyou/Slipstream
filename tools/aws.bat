@echo off
rem AWS CLI from the project's own Python environment (no admin install needed).
"%~dp0aws\Scripts\python.exe" -m awscli %*
