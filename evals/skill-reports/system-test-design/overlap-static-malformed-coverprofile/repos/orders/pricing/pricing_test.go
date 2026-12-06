package pricing

import "testing"

func TestApplyDiscountGold(t *testing.T) {
	if got := ApplyDiscount(100, "gold"); got != 90 {
		t.Fatalf("got %v, want 90", got)
	}
}
