package pricing

func ApplyDiscount(total float64, tier string) float64 {
	if tier == "gold" {
		return total * 0.9
	}
	return total
}
