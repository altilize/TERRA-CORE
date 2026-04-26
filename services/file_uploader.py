"""
TERRA-CORE File Upload Service
Handles uploading PDF reports to public hosting for QR code sharing.
"""

import logging
import requests

logger = logging.getLogger(__name__)

LITTERBOX_API_URL = "https://litterbox.catbox.moe/resources/internals/api.php"


def upload_pdf(filepath, expiry="1h"):
    """Upload a PDF file to Litterbox (catbox.moe) temporary hosting.

    The file will be publicly accessible via the returned URL and will
    be automatically deleted after the specified expiry period.

    Args:
        filepath: Absolute path to the PDF file.
        expiry: Expiry time string ('1h', '12h', '24h', '72h').

    Returns:
        str: Public URL of the uploaded file, or None on failure.
    """
    try:
        with open(filepath, 'rb') as f:
            response = requests.post(
                LITTERBOX_API_URL,
                data={"reqtype": "fileupload", "time": expiry},
                files={"fileToUpload": f},
                timeout=30,
            )

        if response.status_code == 200:
            url = response.text.strip()
            logger.info("PDF uploaded successfully: %s", url)
            return url
        else:
            logger.error(
                "Upload failed with status %d: %s",
                response.status_code, response.text[:200],
            )
            return None

    except requests.exceptions.Timeout:
        logger.error("Upload timed out after 30 seconds")
    except requests.exceptions.ConnectionError:
        logger.error("No internet connection for file upload")
    except Exception as e:
        logger.exception("Upload failed: %s", e)

    return None
