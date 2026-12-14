package geofence

import "testing"

func TestContainsSquare(t *testing.T) {
	square := []Point{{0, 0}, {0, 2}, {2, 2}, {2, 0}}
	if !Contains(square, Point{1, 1}) {
		t.Fatal("expected the centre to be inside")
	}
}
