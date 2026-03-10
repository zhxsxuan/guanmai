import asyncio
import json
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
logger = logging.getLogger()

async def main():
    from app.services.yjy_client import yjy_manager
    from app.config import settings

    logger.info(f"Loaded config: yjy_access_key={settings.yjy_access_key}")
    
    # We will grab the robot key we found earlier for testing
    robot_key = "aae721b3047f46beb5ba77a8fa4a2523"
    
    client = yjy_manager.global_client
    
    try:
        groups = await client.get_group_list(robot_key=robot_key)
        logger.info(f"Successfully fetched {len(groups)} groups.")
        with open("test_groups.json", "w", encoding="utf-8") as f:
            json.dump(groups[:5], f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Failed to fetch groups: {e}")

if __name__ == "__main__":
    asyncio.run(main())
