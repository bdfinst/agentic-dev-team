package api

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPriceHandlerGold(t *testing.T) {
	rec := httptest.NewRecorder()
	PriceHandler(rec, httptest.NewRequest(http.MethodPost, "/price", strings.NewReader(`{"total":100,"tier":"gold"}`)))
	var body map[string]float64
	if err := json.NewDecoder(rec.Body).Decode(&body); err != nil || body["total"] != 90 {
		t.Fatalf("got %v, %v; want total 90", body, err)
	}
}
