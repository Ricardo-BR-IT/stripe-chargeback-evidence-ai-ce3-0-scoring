import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook

def test_analyze_dispute_risk_logic():
    """Verifies score calculation and risk classification for standard payload."""
    payload = {
        "dispute_id": "dp_1QxY2z3A4b5C6d7E8f9G0h1I",
        "has_ip_match": True,
        "has_device_fingerprint": True,
        "has_support_history": True,
        "interaction_count": 5,
        "auto_submit_on_win_probability_gt": 0.92
    }
    result = execute_action("analyze_dispute_risk", payload, {})
    
    # Base score: 0.3 + 0.25 + 0.25 = 0.8
    # Boost: ln(1+5) * 0.05 = 1.7917 * 0.05 = 0.08958
    # Total: 0.8896
    assert result["dispute_id"] == "dp_1QxY2z3A4b5C6d7E8f9G0h1I"
    assert result["win_probability"] == 0.8896
    assert result["risk_level"] == "LOW"
    assert result["recommendation"] == "CONTEST"

def test_secondary_actions_edge_cases():
    """Tests evidence bundle generation and sync logic with B2B context."""
    ctx = {"access_token": "sk_test_123"}
    payload = {"dispute_id": "dp_999", "auto_submit_on_win_probability_gt": 0.96}
    
    # Test bundle generation
    bundle = execute_action("generate_ce3_evidence_bundle", payload, ctx)
    assert bundle["bundle_id"].startswith("evb_")
    assert bundle["auto_submit_eligible"] is False
    
    # Test sync logic
    sync_success = execute_action("sync_evidence_to_stripe_dispute", payload, ctx)
    assert sync_success["status"] == "synced"
    
    sync_queued = execute_action("sync_evidence_to_stripe_dispute", payload, {})
    assert sync_queued["status"] == "queued"

def test_handle_webhook_integration():
    """Verifies webhook classification and state handling."""
    payload = {
        "data": {
            "object": {"id": "dp_123"}
        }
    }
    # Test dispute creation
    res = handle_webhook("charge.dispute.created", payload, {})
    assert res["handled"] is True
    assert res["data"]["dispute_id"] == "dp_123"
    
    # Test payment failure (dunning)
    fail_payload = {"data": {"object": {"last_payment_error": {"decline_code": "insufficient_funds"}}}}
    res_fail = handle_webhook("invoice.payment_failed", fail_payload, {})
    assert res_fail["handled"] is True
    assert res_fail["data"]["strategy"] == "aggressive"

def test_resilience_and_boundaries():
    """Tests invalid inputs and boundary conditions."""
    # Invalid action
    res = execute_action("unknown_action", {}, {})
    assert res["status"] == "unsupported_action"
    
    # Payload type error
    with pytest.raises(ValueError, match="Payload must be a dictionary"):
        execute_action("analyze_dispute_risk", "invalid_payload", {})
        
    # Zero interaction count
    score = execute_action("analyze_dispute_risk", {"dispute_id": "x"}, {})
    assert score["win_probability"] == 0.0
    
    # Max score cap
    high_score_payload = {
        "has_ip_match": True, "has_device_fingerprint": True, 
        "has_support_history": True, "has_shipping_proof": True,
        "interaction_count": 1000
    }
    score_capped = execute_action("analyze_dispute_risk", high_score_payload, {})
    assert score_capped["win_probability"] <= 1.0

def test_fx_reconciliation_math():
    """Verifies financial rounding logic."""
    from handler import calculate_fx_reconciliation
    res = calculate_fx_reconciliation(Decimal("100.00"), Decimal("5.00"), Decimal("0.02"))
    # Gross: 500.00, Fee: 10.00, Net: 490.00
    assert res["gross_local"] == "500.00"
    assert res["fee_deduction"] == "10.00"
    assert res["net_payout"] == "490.00"