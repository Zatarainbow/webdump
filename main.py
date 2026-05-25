#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FastAPI website to automatically dump Python marshal files.
Automatically selects the correct Python version to run the dump script.
"""

import os
import sys
import subprocess
import tempfile
import shutil
import re
from pathlib import Path
from typing import Optional, Dict, Any
from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(
    title="Marshal Dump Tool",
    description="Upload a Python marshal file and automatically dump its contents",
    version="1.0.0"
)

# Directory for temporary files and results
WORK_DIR = Path("/workspace")
TEMP_DIR = WORK_DIR / "temp_uploads"
RESULTS_DIR = WORK_DIR / "results"

# Ensure directories exist
TEMP_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)

# Path to the dump script
DUMP_SCRIPT = WORK_DIR / "dump_marshal.py"


class DumpResult(BaseModel):
    success: bool
    message: str
    python_version: Optional[str] = None
    dump_files: Optional[list] = None
    error: Optional[str] = None


def detect_python_version(file_path: Path) -> Optional[str]:
    """
    Detect Python version from marshal file header.
    Returns version string like '3.11' or None if detection fails.
    """
    try:
        with open(file_path, 'rb') as f:
            header = f.read(4)
        
        # Check if it's a .pyc file with magic number
        if len(header) == 4:
            # Python magic numbers (first 2 bytes indicate version)
            magic = int.from_bytes(header[:2], 'little')
            
            # Common Python version magic numbers
            version_map = {
                0x0A0D: "2.7",   # Python 2.7
                0x0D0A: "2.7",   # Alternative format
                3393: "3.6",     # 0xD3 0x0D
                3394: "3.7",     # 0xD4 0x0D
                3395: "3.8",     # 0xD5 0x0D
                3396: "3.9",     # 0xD6 0x0D
                3397: "3.10",    # 0xD7 0x0D
                3398: "3.11",    # 0xD8 0x0D
                3399: "3.12",    # 0xD9 0x0D
                3400: "3.13",    # 0xDA 0x0D
                3401: "3.14",    # 0xDB 0x0D
            }
            
            # Try direct mapping
            if magic in version_map:
                return version_map[magic]
            
            # Calculate version from magic number
            # Magic = (major << 8) + minor with some offset
            if magic >= 3393:
                base_magic = 3393
                base_version = (3, 6)
                diff = magic - base_magic
                if diff <= 0:
                    major, minor = base_version
                else:
                    minor = base_version[1] + diff
                    major = base_version[0]
                    if minor >= 10:
                        major += minor // 10
                        minor = minor % 10
                return f"{major}.{minor}"
        
        return None
    except Exception as e:
        print(f"Error detecting version: {e}")
        return None


def find_python_executable(version: Optional[str]) -> str:
    """
    Find the best Python executable for the detected version.
    Falls back to default python3 if specific version not found.
    """
    if not version:
        return sys.executable
    
    try:
        major, minor = version.split('.')
        minor = int(minor)
        
        # Try to find specific Python version
        possible_paths = [
            f"/usr/bin/python{version}",
            f"/usr/bin/python{major}.{minor}",
            f"/usr/local/bin/python{version}",
            f"/usr/local/bin/python{major}.{minor}",
            f"python{version}",
            f"python{major}.{minor}",
        ]
        
        for path in possible_paths:
            try:
                result = subprocess.run(
                    [path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0:
                    return path
            except:
                continue
        
        # Fallback to python3
        for path in ["python3", "/usr/bin/python3", "/usr/local/bin/python3"]:
            try:
                result = subprocess.run(
                    [path, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0:
                    return path
            except:
                continue
        
        return sys.executable
    except Exception as e:
        print(f"Error finding Python executable: {e}")
        return sys.executable


@app.get("/", response_class=HTMLResponse)
async def home():
    """Serve the main HTML page."""
    html_content = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Marshal Dump Tool</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 20px;
        }
        .container {
            background: white;
            border-radius: 20px;
            padding: 40px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            max-width: 600px;
            width: 100%;
        }
        h1 {
            color: #333;
            margin-bottom: 10px;
            text-align: center;
        }
        .subtitle {
            color: #666;
            text-align: center;
            margin-bottom: 30px;
        }
        .upload-area {
            border: 3px dashed #667eea;
            border-radius: 10px;
            padding: 40px;
            text-align: center;
            cursor: pointer;
            transition: all 0.3s ease;
            margin-bottom: 20px;
        }
        .upload-area:hover {
            background: #f0f4ff;
            border-color: #764ba2;
        }
        .upload-area.dragover {
            background: #e8eeff;
            border-color: #764ba2;
        }
        .upload-icon {
            font-size: 48px;
            margin-bottom: 15px;
        }
        .file-input {
            display: none;
        }
        .btn {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            padding: 15px 40px;
            border-radius: 30px;
            font-size: 16px;
            cursor: pointer;
            transition: transform 0.2s ease;
            display: block;
            width: 100%;
            margin-top: 20px;
        }
        .btn:hover {
            transform: translateY(-2px);
        }
        .btn:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }
        .result {
            margin-top: 30px;
            padding: 20px;
            border-radius: 10px;
            display: none;
        }
        .result.success {
            background: #d4edda;
            border: 1px solid #c3e6cb;
            color: #155724;
        }
        .result.error {
            background: #f8d7da;
            border: 1px solid #f5c6cb;
            color: #721c24;
        }
        .loading {
            display: none;
            text-align: center;
            margin-top: 20px;
        }
        .spinner {
            border: 4px solid #f3f3f3;
            border-top: 4px solid #667eea;
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
            margin: 0 auto 15px;
        }
        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        .file-info {
            margin-top: 15px;
            padding: 10px;
            background: #f8f9fa;
            border-radius: 5px;
            font-size: 14px;
        }
        .download-links {
            margin-top: 20px;
        }
        .download-links a {
            display: inline-block;
            margin: 5px;
            padding: 10px 20px;
            background: #667eea;
            color: white;
            text-decoration: none;
            border-radius: 5px;
            transition: background 0.2s;
        }
        .download-links a:hover {
            background: #764ba2;
        }
        pre {
            background: #f4f4f4;
            padding: 15px;
            border-radius: 5px;
            overflow-x: auto;
            max-height: 400px;
            overflow-y: auto;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>🐍 Marshal Dump Tool</h1>
        <p class="subtitle">Upload a Python marshal/pyc file to automatically dump its contents</p>
        
        <form id="uploadForm" enctype="multipart/form-data">
            <div class="upload-area" id="uploadArea">
                <div class="upload-icon">📁</div>
                <p><strong>Click to upload</strong> or drag and drop</p>
                <p style="color: #999; margin-top: 10px;">Supports .pyc, .pyo, and marshal files</p>
                <input type="file" id="fileInput" class="file-input" name="file" accept=".pyc,.pyo,.py,.marshal">
            </div>
            
            <div class="file-info" id="fileInfo" style="display: none;"></div>
            
            <button type="submit" class="btn" id="submitBtn" disabled>
                🚀 Dump File
            </button>
        </form>
        
        <div class="loading" id="loading">
            <div class="spinner"></div>
            <p>Processing your file...</p>
            <p style="color: #666; font-size: 14px; margin-top: 10px;">Auto-detecting Python version and running dump script</p>
        </div>
        
        <div class="result" id="result"></div>
    </div>
    
    <script>
        const uploadArea = document.getElementById('uploadArea');
        const fileInput = document.getElementById('fileInput');
        const fileInfo = document.getElementById('fileInfo');
        const submitBtn = document.getElementById('submitBtn');
        const loading = document.getElementById('loading');
        const result = document.getElementById('result');
        const uploadForm = document.getElementById('uploadForm');
        
        let selectedFile = null;
        
        uploadArea.addEventListener('click', () => fileInput.click());
        
        uploadArea.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadArea.classList.add('dragover');
        });
        
        uploadArea.addEventListener('dragleave', () => {
            uploadArea.classList.remove('dragover');
        });
        
        uploadArea.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadArea.classList.remove('dragover');
            const files = e.dataTransfer.files;
            if (files.length > 0) {
                handleFile(files[0]);
            }
        });
        
        fileInput.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                handleFile(e.target.files[0]);
            }
        });
        
        function handleFile(file) {
            selectedFile = file;
            fileInfo.style.display = 'block';
            fileInfo.innerHTML = `
                <strong>Selected file:</strong> ${file.name}<br>
                <strong>Size:</strong> ${(file.size / 1024).toFixed(2)} KB
            `;
            submitBtn.disabled = false;
        }
        
        uploadForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            if (!selectedFile) return;
            
            const formData = new FormData();
            formData.append('file', selectedFile);
            
            loading.style.display = 'block';
            result.style.display = 'none';
            submitBtn.disabled = true;
            
            try {
                const response = await fetch('/dump', {
                    method: 'POST',
                    body: formData
                });
                
                const data = await response.json();
                
                loading.style.display = 'none';
                result.style.display = 'block';
                
                if (data.success) {
                    result.className = 'result success';
                    let html = `<h3>✅ Success!</h3>`;
                    html += `<p><strong>Python Version:</strong> ${data.python_version || 'Auto-detected'}</p>`;
                    html += `<p><strong>Message:</strong> ${data.message}</p>`;
                    
                    if (data.dump_files && data.dump_files.length > 0) {
                        html += `<div class="download-links"><h4>Dump Files:</h4>`;
                        data.dump_files.forEach(file => {
                            html += `<a href="/download/${file}" target="_blank">📄 ${file}</a>`;
                        });
                        html += `</div>`;
                    }
                    
                    if (data.output) {
                        html += `<h4>Output:</h4><pre>${escapeHtml(data.output)}</pre>`;
                    }
                    
                    result.innerHTML = html;
                } else {
                    result.className = 'result error';
                    result.innerHTML = `
                        <h3>❌ Error</h3>
                        <p><strong>Message:</strong> ${data.message || data.error || 'Unknown error'}</p>
                        ${data.traceback ? `<pre>${escapeHtml(data.traceback)}</pre>` : ''}
                    `;
                }
            } catch (error) {
                loading.style.display = 'none';
                result.style.display = 'block';
                result.className = 'result error';
                result.innerHTML = `
                    <h3>❌ Error</h3>
                    <p><strong>Message:</strong> ${error.message}</p>
                `;
            } finally {
                submitBtn.disabled = false;
            }
        });
        
        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
    </script>
</body>
</html>
"""
    return HTMLResponse(content=html_content)


@app.post("/dump")
async def dump_file(file: UploadFile = File(...)):
    """
    Upload a marshal/pyc file and dump its contents.
    Automatically detects Python version and runs the appropriate interpreter.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")
    
    # Create a unique session ID
    import uuid
    session_id = str(uuid.uuid4())
    session_dir = RESULTS_DIR / session_id
    session_dir.mkdir(exist_ok=True)
    
    temp_file_path = None
    
    try:
        # Save uploaded file
        temp_file_path = TEMP_DIR / f"{session_id}_{file.filename}"
        with open(temp_file_path, 'wb') as f:
            content = await file.read()
            f.write(content)
        
        # Detect Python version from file
        detected_version = detect_python_version(temp_file_path)
        
        # Find appropriate Python executable
        python_exe = find_python_executable(detected_version)
        
        # Get actual Python version
        try:
            version_result = subprocess.run(
                [python_exe, "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            actual_version = version_result.stdout.strip() or version_result.stderr.strip()
        except:
            actual_version = "Unknown"
        
        # Prepare output directory for dumps
        dump_output_dir = session_dir / f"{Path(file.filename).stem}_dump"
        dump_output_dir.mkdir(exist_ok=True)
        
        # Copy dump script to session directory
        session_script = session_dir / "dump_marshal.py"
        shutil.copy(DUMP_SCRIPT, session_script)
        
        # Run the dump script
        # We need to modify the script to work non-interactively
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        
        # Change to session directory so dump files are created there
        process = subprocess.run(
            [python_exe, str(session_script)],
            input=str(temp_file_path) + '\n',
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(session_dir),
            env=env
        )
        
        # Collect dump files from session directory (script creates them in cwd)
        dump_files = []
        for item in session_dir.iterdir():
            if item.is_file() and item.suffix == '.txt':
                # Move to dump output dir
                shutil.move(str(item), str(dump_output_dir / item.name))
                dump_files.append(f"{session_id}/{item.name}")
        
        # Also check the _dump subdirectory that the script creates
        script_dump_dir = session_dir / f"{Path(file.filename).stem}_dump"
        if script_dump_dir.exists():
            for f in script_dump_dir.iterdir():
                if f.is_file():
                    dump_files.append(f"{session_id}/{f.name}")
        
        # Determine success
        success = process.returncode == 0 or "dump count" in process.stdout.lower()
        
        return JSONResponse(content={
            "success": success,
            "message": "File dumped successfully" if success else "Dump completed with warnings",
            "python_version": actual_version,
            "detected_version": detected_version,
            "dump_files": dump_files,
            "output": process.stdout,
            "stderr": process.stderr if not success else None
        })
        
    except subprocess.TimeoutExpired:
        return JSONResponse(content={
            "success": False,
            "message": "Processing timed out",
            "error": "The file took too long to process"
        }, status_code=408)
        
    except Exception as e:
        import traceback
        return JSONResponse(content={
            "success": False,
            "message": str(e),
            "error": str(e),
            "traceback": traceback.format_exc()
        }, status_code=500)
        
    finally:
        # Cleanup temp file but keep results for download
        if temp_file_path and temp_file_path.exists():
            try:
                temp_file_path.unlink()
            except:
                pass


@app.get("/download/{session_id}/{filename}")
async def download_file(session_id: str, filename: str):
    """Download a dumped file."""
    from fastapi.responses import FileResponse
    
    file_path = RESULTS_DIR / session_id / filename
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="text/plain"
    )


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "python_version": sys.version}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
