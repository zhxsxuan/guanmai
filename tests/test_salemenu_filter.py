import pytest
from unittest.mock import AsyncMock, patch
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.sku_service import match_items, SKUCache

@pytest.fixture
def mock_skus():
    """Mock a catalog containing SKUs from three different salemenus."""
    return [
        SKUCache(
            gm_sku_id="SKU_A_1", name="大白菜_A", aliases=["白菜A"],
            gm_customer_id="CUST_1", salemenu_id="SALE_A", sale_price=100
        ),
        SKUCache(
            gm_sku_id="SKU_B_1", name="猪肉_B", aliases=["五花肉B"],
            gm_customer_id="CUST_1", salemenu_id="SALE_B", sale_price=200
        ),
        SKUCache(
            gm_sku_id="SKU_C_1", name="龙虾_C", aliases=["澳洲龙虾C"],
            gm_customer_id="CUST_1", salemenu_id="SALE_C", sale_price=3000
        ),
    ]

@pytest.mark.asyncio
async def test_match_items_with_multiple_salemenus(mock_skus):
    """Test that match_items correctly filters the catalog using the provided salemenu_ids."""
    db_mock = AsyncMock(spec=AsyncSession)
    
    # We will mock load_sku_catalog directly instead of full DB to just test the matcher integration
    # Wait, load_sku_catalog uses the actual DB execute. Let's mock load_sku_catalog.
    
    with patch("app.services.sku_service.load_sku_catalog", new_callable=AsyncMock) as mock_load:
        # Simulate load_sku_catalog returning only items from SALE_A and SALE_B
        mock_load.return_value = [sku for sku in mock_skus if sku.salemenu_id in ["SALE_A", "SALE_B"]]
        
        items_to_match = [
            {"raw_name": "大白菜_A", "quantity": 1, "unit": "个"},
            {"raw_name": "猪肉_B", "quantity": 2, "unit": "斤"},
            {"raw_name": "龙虾_C", "quantity": 1, "unit": "只"}, # Should fail since SALE_C isn't loaded
        ]
        
        # Test the matching itself, which internally calls load_sku_catalog
        result = await match_items(db_mock, items_to_match, customer_id="CUST_1", salemenu_ids=["SALE_A", "SALE_B"])
        
        # Verify load_sku_catalog was called with correct arguments
        mock_load.assert_called_once_with(db_mock, customer_id="CUST_1", salemenu_ids=["SALE_A", "SALE_B"])
        
        # Check results
        assert result[0]["suggest_sku_id"] == "SKU_A_1"
        assert result[0]["confidence"] > 0.9
        
        assert result[1]["suggest_sku_id"] == "SKU_B_1"
        assert result[1]["confidence"] > 0.9
        
        # The third one should have failed because SALE_C is not in the allowed salemenus
        assert result[2]["suggest_sku_id"] is None
        assert result[2]["confidence"] == 0.0
