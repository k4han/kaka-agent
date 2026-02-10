"""Gmail Tool — Read and manage emails via Google API."""

import base64
import logging
import os
import pickle
from typing import List, Optional

from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from langchain_core.tools import StructuredTool

from agent.config import settings

logger = logging.getLogger(__name__)


class GmailToolkit:
    """Toolkit for interacting with Gmail."""

    def __init__(self):
        self.creds = None
        self.service = None

    def _authenticate(self):
        """Authenticate with Gmail API using OAuth 2.0."""
        if self.service:
            return

        creds = None
        # The file token.pickle stores the user's access and refresh tokens
        if os.path.exists(settings.gmail.token_path):
            with open(settings.gmail.token_path, "rb") as token:
                creds = pickle.load(token)

        # If there are no (valid) credentials available, let the user log in.
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not os.path.exists(settings.gmail.credentials_path):
                    raise FileNotFoundError(
                        f"Credentials file not found at {settings.gmail.credentials_path}. "
                        "Please download it from Google Cloud Console."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    settings.gmail.credentials_path, settings.gmail.scopes
                )
                # 'run_console' is deprecated/removed. We must use 'run_local_server'.
                # We typically rely on the library to print the URL if it can't open the browser.
                # using port=0 lets it pick a free port.
                print("Lauching local server for authentication...")
                print("If a browser does not open, please check the output for a URL.")
                creds = flow.run_local_server(port=0)
            
            # Save the credentials for the next run
            with open(settings.gmail.token_path, "wb") as token:
                pickle.dump(creds, token)

        self.creds = creds
        self.service = build("gmail", "v1", credentials=creds)

    def list_unread_emails(self, limit: int = 10) -> str:
        """List unread emails from the inbox.
        
        Args:
            limit: Maximum number of emails to return (default: 10).
            
        Returns:
            A string containing a summary of unread emails (ID, Sender, Subject, Snippet).
        """
        try:
            self._authenticate()
            results = (
                self.service.users()
                .messages()
                .list(userId="me", q="is:unread", maxResults=limit)
                .execute()
            )
            messages = results.get("messages", [])

            if not messages:
                return "No unread messages found."

            output = []
            for msg in messages:
                msg_detail = (
                    self.service.users()
                    .messages()
                    .get(userId="me", id=msg["id"], format="metadata")
                    .execute()
                )
                headers = msg_detail.get("payload", {}).get("headers", [])
                subject = next(
                    (h["value"] for h in headers if h["name"] == "Subject"), "(No Subject)"
                )
                sender = next(
                    (h["value"] for h in headers if h["name"] == "From"), "(Unknown)"
                )
                snippet = msg_detail.get("snippet", "")
                
                output.append(
                    f"ID: {msg['id']}\nFrom: {sender}\nSubject: {subject}\nSnippet: {snippet}\n---"
                )

            return "\n".join(output)

        except Exception as e:
            logger.error(f"Error listing unread emails: {e}")
            return f"Error listing unread emails: {e}"

    def get_email_content(self, message_id: str) -> str:
        """Get the full content of a specific email.
        
        Args:
            message_id: The ID of the email message to retrieve.
            
        Returns:
            The full queryable content of the email.
        """
        try:
            self._authenticate()
            message = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )

            payload = message.get("payload", {})
            parts = payload.get("parts", [])
            body = ""

            if not parts:
                # If no parts, body might be in 'body' field
                data = payload.get("body", {}).get("data")
                if data:
                    body = base64.urlsafe_b64decode(data).decode("utf-8")
            else:
                for part in parts:
                    if part.get("mimeType") == "text/plain":
                         data = part.get("body", {}).get("data")
                         if data:
                             body += base64.urlsafe_b64decode(data).decode("utf-8")

            if not body:
                body = "(No readable text content found)"
            
            headers = payload.get("headers", [])
            subject = next(
                (h["value"] for h in headers if h["name"] == "Subject"), "(No Subject)"
            )
            sender = next(
                (h["value"] for h in headers if h["name"] == "From"), "(Unknown)"
            )
            date = next(
                (h["value"] for h in headers if h["name"] == "Date"), "(Unknown)"
            )

            return f"From: {sender}\nDate: {date}\nSubject: {subject}\n\n{body}"

        except Exception as e:
            logger.error(f"Error getting email content: {e}")
            return f"Error getting email content: {e}"

    def get_tools(self) -> List[StructuredTool]:
        """Return the list of tools."""
        return [
            StructuredTool.from_function(
                func=self.list_unread_emails,
                name="gmail_list_unread",
                description="List unread emails from the inbox. Returns ID, Sender, Subject, and Snippet.",
            ),
            StructuredTool.from_function(
                func=self.get_email_content,
                name="gmail_get_content",
                description="Get the full content of a specific email by its ID.",
            ),
        ]
