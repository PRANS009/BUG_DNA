import logging

import uvicorn

from app.main import app

if __name__ == "__main__":
    config = app.state.settings
    logging.basicConfig(level=config.log_level)
    uvicorn.run(
        "app.main:app",
        host=config.host,
        port=config.port,
        reload=config.debug,
        log_level=config.log_level.lower(),
        access_log=False,
    )
