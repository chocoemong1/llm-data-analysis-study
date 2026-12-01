@echo off
setlocal
pushd "%~dp0"
if not defined CH14_PYTHON set "CH14_PYTHON=python"
"%CH14_PYTHON%" run_pipeline.py %*
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
