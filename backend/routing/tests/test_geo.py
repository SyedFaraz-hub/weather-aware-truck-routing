from django.test import SimpleTestCase

from routing import geo


class GeoTests(SimpleTestCase):
    def test_haversine_known_distance(self):
        # Chicago -> Memphis is roughly 482 miles as the crow flies
        d = geo.haversine_mi((41.8781, -87.6298), (35.1495, -90.0490))
        self.assertAlmostEqual(d, 482, delta=6)

    def test_locate_and_interpolate(self):
        coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
        cum = [0.0, 10.0, 30.0]
        i, frac = geo.locate(cum, 20.0)
        self.assertEqual((i, round(frac, 3)), (1, 0.5))
        lat, lon = geo.point_at(coords, cum, 20.0)
        self.assertAlmostEqual(lon, 1.5)
        # clamped at both ends
        self.assertEqual(geo.point_at(coords, cum, -5), (0.0, 0.0))
        self.assertEqual(geo.point_at(coords, cum, 99), (0.0, 2.0))

    def test_slice_polyline_keeps_interior_vertices(self):
        coords = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0), (0.0, 3.0)]
        cum = [0.0, 10.0, 20.0, 30.0]
        piece = geo.slice_polyline(coords, cum, 5.0, 25.0)
        self.assertEqual(piece[0], (0.0, 0.5))
        self.assertEqual(piece[-1], (0.0, 2.5))
        self.assertIn((0.0, 1.0), piece)
        self.assertIn((0.0, 2.0), piece)

    def test_simplify_drops_collinear_points_but_keeps_corners(self):
        line = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0), (1.0, 2.0)]
        out = geo.simplify(line, 0.01)
        self.assertEqual(out, [(0.0, 0.0), (0.0, 2.0), (1.0, 2.0)])
