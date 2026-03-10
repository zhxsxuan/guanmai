import asyncio
import sys
import json
import logging
import time

# Configure logging to see output clearly in a file
logging.basicConfig(filename="test_yjy.log", filemode="w", level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", encoding="utf-8")
logger = logging.getLogger("test_yjy")

async def main():
    logger.info("Starting up database and global YJY client...")
    from app.services.yjy_client import yjy_manager
    from app.config import settings
    
    logger.info(f"Loaded config: yjy_access_key={settings.yjy_access_key}")
    
    if not yjy_manager.is_global_configured:
        logger.error("Global Youjiyun client is not configured via .env!")
        return
        
    logger.info("Starting client manager...")
    await yjy_manager.start_all()
    
    logger.info("Waiting 10 seconds for WebSocket to establish...")
    await asyncio.sleep(10)
    
    client = yjy_manager.get_client()
    if client and client._ws:
        logger.info("✅ Youjiyun Global WebSocket is SUCCESSFULLY CONNECTED AND OPEN.")
        
        # Test pulling robots
        try:
            robots = await client.get_robot_list()
            logger.info(f"✅ Successfully fetched {len(robots)} robots from Youjiyun API.")
            with open("test_result.json", "w", encoding="utf-8") as f:
                json.dump({"status": "success", "connected": True, "robots": robots}, f, ensure_ascii=False, indent=2)
            for r in robots:
                logger.info(f"  - Robot: {r.get('robotName')} (key: {r.get('robotKey')})")
        except Exception as e:
            logger.error(f"❌ Failed to fetch robots: {e}")
            with open("test_result.json", "w", encoding="utf-8") as f:
                json.dump({"status": "error", "connected": True, "error": str(e)}, f, ensure_ascii=False, indent=2)
            
    else:
        logger.error("❌ Youjiyun Global WebSocket failed to connect.")
        with open("test_result.json", "w", encoding="utf-8") as f:
            json.dump({"status": "error", "connected": False}, f, ensure_ascii=False, indent=2)
        
    logger.info("Stopping client manager...")
    await yjy_manager.stop_all()

if __name__ == "__main__":
    asyncio.run(main())
