package api

import (
	"encoding/json"
	"net/http"

	"example.com/orders/pricing"
)

type priceRequest struct {
	Total float64 `json:"total"`
	Tier  string  `json:"tier"`
}

func PriceHandler(w http.ResponseWriter, r *http.Request) {
	var req priceRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	json.NewEncoder(w).Encode(map[string]float64{"total": pricing.ApplyDiscount(req.Total, req.Tier)})
}
