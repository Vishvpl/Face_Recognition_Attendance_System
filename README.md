# Face Recognition Attendance System

AI-powered attendance system using face recognition technology.

## Quick Start

**Double-click `START.bat`** - That's it! 🚀

The application will:
- ✅ Check Python installation
- ✅ Install dependencies automatically
- ✅ Download AI models
- ✅ Initialize database
- ✅ Start the server
- ✅ Open in your browser

## Requirements

- **Python 3.8+** (with pip)
- **Webcam** (for capturing student photos)
- **Windows OS**

## Default Admin Credentials

```
Email: admin@local
Password: Admin@123
```

## Features

- 🎯 **Seamless Attendance** - Just capture face, AI does the rest
- 🔒 **Secure** - Proxy attendance impossible
- 📊 **Reports** - Export attendance records
- 👥 **Student Management** - Register students with face training
- 🎨 **Modern UI** - Clean, responsive interface

## Technology Stack

- **Backend**: Python, FastAPI, SQLAlchemy
- **Frontend**: HTML5, JavaScript, CSS3
- **Face Recognition**: Dlib (ResNet-34, 128-D encodings)
- **Face Detection**: OpenCV Haar Cascade + Dlib HOG
- **Database**: SQLite
- **Authentication**: JWT, bcrypt

## Project Structure

```
├── START.bat           # One-click starter (USE THIS!)
├── api/                # FastAPI backend
├── core/               # Face recognition engine
├── gui/                # Frontend SPA
├── models/             # AI models (auto-downloaded)
├── data/faces/         # Student face datasets
├── storage/            # SQLite database
└── requirements.txt    # Python dependencies
```

## Support

If you encounter issues:
1. Ensure Python 3.8+ is installed and in PATH
2. Check webcam permissions
3. Run `START.bat` as Administrator if needed

---

**Made with ❤️ using AI Face Recognition**

