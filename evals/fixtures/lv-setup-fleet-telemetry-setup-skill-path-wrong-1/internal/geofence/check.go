package geofence

type Point struct{ Lat, Lon float64 }

// Contains reports whether p lies inside the polygon.
func Contains(polygon []Point, p Point) bool {
	inside := false
	for i, j := 0, len(polygon)-1; i < len(polygon); j, i = i, i+1 {
		if (polygon[i].Lat > p.Lat) != (polygon[j].Lat > p.Lat) &&
			p.Lon < (polygon[j].Lon-polygon[i].Lon)*(p.Lat-polygon[i].Lat)/(polygon[j].Lat-polygon[i].Lat)+polygon[i].Lon {
			inside = !inside
		}
	}
	return inside
}
