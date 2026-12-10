# Chart 1.0.25

Supported paths are a fresh install and an in-place upgrade from chart 1.0.24. Both charts use AnythingLLM 1.18.0. Keep the original persistent storage, including the database, .env and comkey. Chart 1.0.25 does not export configuration from an older container or create a migration backup.

The main container starts as UID 1000. When the persistent .env is missing, it sets storage and comkey to mode 0770 and initializes .env from the image with mode 0600. Otherwise it reuses the existing .env and leaves directory and file permissions in place.

Charts earlier than 1.0.23 kept .env in the container layer, so a direct upgrade from them loses it and starts the existing database with the image's default .env. Accounts, workspaces and documents stay in the database; the LLM provider settings and the single-user password, which lived in .env, must be configured again.
