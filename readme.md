📘 README.md
# Chuiki Logger System

A complete desktop-based logging and job management system built with Python and Tkinter.  

This application is designed for organizations that need to manage users, assign jobs, track logs, exchange messages, handle feedback, and monitor tasks all in one place.

🚀 Features

👤 User Management
- Add, remove, modify users (Admin only)
- Reset user passwords
- Assign roles: `Admin`, `Service Coordinator`, `Engineer`

🛠️ Job Management
- Service Coordinators can assign jobs to engineers
- Engineers can **accept** or **reject** jobs (with a reason logged)
- Completed jobs are automatically logged
- Logs can be **viewed, edited, and exported** to CSV

📨 Messaging & Notifications
- Send and receive messages between users
- Mark messages as read individually or view unread counts
- Notifications for job assignments, new messages, and updates
- “Mark all as read” button for notifications

🗂️ Feedback System
- Engineers can submit feedback
- Admins can view and mark feedback as addressed

📊 Logs & Export
- All activity is logged and can be viewed or exported as a `.csv` file

📁 Project Structure



├── logger_system_v17.py # Main application file
├── logger_system.db # SQLite database (created automatically if missing)
├── README.md # This file
└── requirements.txt # (Optional) Dependency list


⚙️ Installation

1. Install Python 3.11 or newer (https://www.python.org/downloads/)
2. Clone or download this project folder.
3. (Optional) Create a virtual environment:

```bash
python -m venv venv
venv\Scripts\activate  # (on Windows)


Install dependencies (if any — none required for basic use):

pip install pillow   # Only needed if you want image/icon support

▶️ Running the Application

From the project folder:

python logger_system.py


✅ On first launch:

You’ll be prompted to set a company name and create the first admin account.

After setup, login with the admin credentials to manage the system.

🗄️ Database

The app uses a local SQLite database (logger_system.db) which is created automatically if not found.

You can back it up or move it — it contains all users, jobs, messages, and logs.

🧪 Troubleshooting

❌ "No module named tkinter" — Install Tkinter. (On most Windows systems, it’s already included.)

❌ App doesn't open — Ensure Python 3.11+ is installed and you're running the correct file.

❌ UI elements cut off — Try maximizing the window or setting a higher screen resolution.

🏆 Author

Chuiki - Logger System.
Developed with ❤️ in Python + Tkinter.