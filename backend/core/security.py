"""AES-256-GCM encryption for CCXT API keys at rest."""

import base64
import os
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class KeyEncryption:
    """AES-256-GCM encryption for sensitive API credentials."""

    def __init__(self, master_key: Optional[str] = None):
        self.master_key = master_key or os.getenv("MASTER_ENCRYPTION_KEY", "")
        if not self.master_key:
            raise ValueError("MASTER_ENCRYPTION_KEY must be set")
        
        if len(self.master_key) != 32:
            import hashlib
            self.master_key = hashlib.sha256(self.master_key.encode()).digest()
        else:
            self.master_key = self.master_key.encode()
        
        self.aesgcm = AESGCM(self.master_key)

    def encrypt(self, plaintext: str) -> str:
        """Encrypt plaintext using AES-256-GCM.
        
        Returns base64-encoded ciphertext with nonce prepended.
        """
        nonce = os.urandom(12)
        ciphertext = self.aesgcm.encrypt(nonce, plaintext.encode(), None)
        
        encrypted = base64.b64encode(nonce + ciphertext).decode()
        return encrypted

    def decrypt(self, encrypted: str) -> str:
        """Decrypt base64-encoded ciphertext.
        
        Expects nonce (12 bytes) + ciphertext + auth tag (16 bytes).
        """
        data = base64.b64decode(encrypted.encode())
        
        nonce = data[:12]
        ciphertext = data[12:]
        
        plaintext = self.aesgcm.decrypt(nonce, ciphertext, None)
        return plaintext.decode()


class APIKeyStore:
    """Secure storage for encrypted exchange API keys per workspace."""

    def __init__(self, db_session):
        self.db_session = db_session
        self.encryption = KeyEncryption()

    def store_keys(
        self,
        workspace_id: str,
        exchange: str,
        api_key: str,
        api_secret: str,
        passphrase: Optional[str] = None,
    ) -> dict:
        """Store encrypted API keys for a workspace."""
        from sqlalchemy import text
        
        keys_data = {
            "api_key": api_key,
            "api_secret": api_secret,
            "passphrase": passphrase,
        }
        
        import json
        encrypted = self.encryption.encrypt(json.dumps(keys_data))
        
        self.db_session.execute(
            text("""
                INSERT INTO exchange_api_keys 
                (workspace_id, exchange, encrypted_keys)
                VALUES (:workspace_id, :exchange, :encrypted_keys)
                ON CONFLICT (workspace_id, exchange) 
                DO UPDATE SET encrypted_keys = :encrypted_keys
            """),
            {
                "workspace_id": workspace_id,
                "exchange": exchange,
                "encrypted_keys": encrypted,
            }
        )
        self.db_session.commit()
        
        return {"success": True}

    def get_keys(self, workspace_id: str, exchange: str) -> Optional[dict]:
        """Retrieve decrypted API keys for a workspace."""
        from sqlalchemy import text
        
        result = self.db_session.execute(
            text("""
                SELECT encrypted_keys 
                FROM exchange_api_keys 
                WHERE workspace_id = :workspace_id AND exchange = :exchange
            """),
            {"workspace_id": workspace_id, "exchange": exchange}
        ).fetchone()
        
        if not result or not result[0]:
            return None
        
        import json
        decrypted = self.encryption.decrypt(result[0])
        return json.loads(decrypted)

    def delete_keys(self, workspace_id: str, exchange: str) -> bool:
        """Delete stored API keys for a workspace."""
        from sqlalchemy import text
        
        self.db_session.execute(
            text("""
                DELETE FROM exchange_api_keys 
                WHERE workspace_id = :workspace_id AND exchange = :exchange
            """),
            {"workspace_id": workspace_id, "exchange": exchange}
        )
        self.db_session.commit()
        return True