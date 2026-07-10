# WhatsApp Automation Pro

A professional desktop application built with Python to automate WhatsApp messaging. It allows you to upload local Excel or CSV files to extract mobile numbers intelligently and uses `pywhatkit` to send customized scheduled messages.

## Features

- **Smart Mobile Extraction**: Extracts Indian mobile numbers (10 digits starting with 6-9) from any local Excel (.xlsx, .xls) or CSV file, regardless of the format or column names.
- **Multi-Schedule Support**: Upload a single file and create multiple schedules for it. Each schedule can have its own Date, Time, and Custom Message.
- **WhatsApp Automation**: Uses `pywhatkit` to send messages via WhatsApp Web.
- **Background Scheduling**: Run tasks immediately or schedule them (background polling every 30s).
- **Modern GUI**: Built with CustomTkinter for a sleek dark/light mode experience.

## Prerequisites

1. **Python 3.12+**
2. **Chrome Browser** with an active logged-in session of WhatsApp Web.

## Installation

1. Clone or extract the project directory.
2. Open a terminal in the project directory.
3. Install the required Python packages:
   ```bash
   pip install -r requirements.txt
   ```

## Running the Application

```bash
python main.py
```

## Workflow

1. Go to the **Tasks** tab and click **Upload File & Create Schedules**.
2. **Browse** for an Excel or CSV file. If it's an Excel file with multiple sheets, select the target Worksheet from the dropdown.
3. Enter a **Task Name** to identify this file upload.
4. Add one or more **Schedules**. For each schedule, specify:
   - Date (`YYYY-MM-DD`)
   - Time (`HH:MM`)
   - Message Delay (seconds)
   - Custom Message
5. Click **Save All**. The scheduler will automatically pick up and execute the schedules at the specified times.

## Troubleshooting

- **WhatsApp Fails to Send**: Ensure your default browser is logged into WhatsApp Web. `pywhatkit` opens a new tab and simulates keyboard presses. Keep your computer unlocked and do not switch active windows while a task is sending.
- **Pywhatkit Timings**: If internet is slow, messages might fail before WhatsApp Web fully loads. Increase the delay in your schedules.
- **Missing File Error**: If you delete or move the uploaded Excel/CSV file after creating the schedules, the application will not be able to read it when the time comes to execute the automation. Do not move files once scheduled.
