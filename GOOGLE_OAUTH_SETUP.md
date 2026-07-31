# Google Sign-In Setup Guide

To enable official, live Google Sign-In for the Techpanda Job Automation Platform, please follow these steps:

### 1. Create a Project on Google Cloud Console
1. Go to the [Google Cloud Console](https://console.cloud.google.com/).
2. Select your organization/project, or click **New Project** to create one.
3. Name your project (e.g., `Techpanda Automation`) and click **Create**.

### 2. Configure the OAuth Consent Screen
1. In the left sidebar, navigate to **APIs & Services > OAuth consent screen**.
2. Select **External** (accessible to any Google account) and click **Create**.
3. Fill in the required fields:
   - **App name**: `Techpanda App`
   - **User support email**: *Your email address*
   - **Developer contact information**: *Your email address*
4. Click **Save and Continue** (skip Scopes and Test Users screens).

### 3. Create OAuth Client Credentials
1. In the left sidebar, navigate to **APIs & Services > Credentials**.
2. Click **+ Create Credentials** at the top and select **OAuth client ID**.
3. Under **Application type**, select **Web application**.
4. Scroll down to configure authorized origins:
   - **Authorized JavaScript origins**: Click **+ Add URI** and enter:
     - `http://localhost:8000`
     - `http://127.0.0.1:8000`
   - **Authorized redirect URIs**: Click **+ Add URI** and enter:
     - `http://localhost:8000/`
     - `http://127.0.0.1:8000/`
5. Click **Create**.

### 4. Configure your `.env` File
1. Copy the generated **Client ID** (ends with `.apps.googleusercontent.com`).
2. Open your project `.env` file at the root.
3. Add the following line at the end of the file:
   ```env
   GOOGLE_CLIENT_ID=your_copied_client_id_here.apps.googleusercontent.com
   ```

### 5. Start the Server
1. Run the server using:
   ```powershell
   python main.py api
   ```
2. Open `http://localhost:8000` in your web browser. The Google Sign-In button will now render live and authenticate official Google accounts.
