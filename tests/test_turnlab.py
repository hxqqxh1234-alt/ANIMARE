import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import demo
from turnlab import Grid, Mark, fit, middle_weight, move, projected_support, sample, weakest


class Transfers(unittest.TestCase):
    def test_node_hits_include_right_and_bottom_boundaries(self):
        g = Grid(3, 5)
        for i, p in enumerate(g.nodes()):
            self.assertEqual(g.stencil(p), ((i, 1.0),))

    def test_partition_and_affine_precision(self):
        g = Grid(3, 2)
        nodes = [(2*x-3*y, x+4*y) for x,y in g.nodes()]
        for x,y in ((.2,.9),(.8,.24),(1,.92),(.15,0)):
            row = g.stencil((x,y))
            self.assertAlmostEqual(sum(w for _,w in row), 1)
            a,b = sample(nodes,row)
            self.assertAlmostEqual(a, 2*x-3*y)
            self.assertAlmostEqual(b, x+4*y)

    def test_nested_transfer_matches_explicit_two_pass_warp(self):
        parent, child = Grid(4, 3), Grid(2, 2)
        mounted = [(.08 + x*.73, .2 + y*.54 + .09*x*y) for x,y in child.nodes()]
        nodes = [(x*.8+y*y, y-.07*math.sin(x*7)) for x,y in parent.nodes()]
        warped = [sample(nodes,parent.stencil(p)) for p in mounted]
        for p in ((.3,.2),(.74,.53),(.33,.9),(1,1)):
            expected = sample(warped,child.stencil(p))
            actual = sample(nodes,parent.through(child,mounted,p))
            self.assertLess(math.dist(expected,actual), 1e-12)

    def test_bad_inputs_rejected(self):
        g = Grid(1,1)
        for invalid in ((-1,0),(1.00001,0),(math.nan,0),(0,math.inf)):
            with self.assertRaises(ValueError):
                g.stencil(invalid)
        for n in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                Grid(1,n)
        with self.assertRaises(ValueError):
            g.through(g,[(0,0)],(.3,.5))
        with self.assertRaises(ValueError):
            sample(g.nodes(), ((-1, 1),))


class Fitting(unittest.TestCase):
    def test_known_weighted_solution(self):
        g = Grid(1,1)
        row = g.stencil((0,0))
        marks = [Mark(row,(2,3),2), Mark(row,(4,1),1)]
        d = fit(g,marks,ridge=1,slope=0,bend=0)
        self.assertAlmostEqual(d[0][0], (4*2+4)/6)
        self.assertAlmostEqual(d[0][1], (4*3+1)/6)
        self.assertEqual(d[1:], ((0.,0.),)*3)

    def test_affine_displacement_has_no_bending_cost(self):
        g = Grid(4, 2)
        marks = [Mark(g.stencil((x,y)),(.1*x-.15*y,.2*x+.02)) for x,y in g.nodes()]
        d = fit(g,marks,ridge=1e-6,slope=0,bend=4.5)
        for v, m in zip(d, marks, strict=True):
            self.assertLess(math.dist(v,m.delta),1e-9)

    def test_zero_residual_gives_zero_update(self):
        g = Grid(3, 2)
        offsets = fit(g, [Mark(g.stencil((.4,.45)), (0,0))])
        self.assertEqual(move(g.nodes(),offsets,1),g.nodes())

    def test_reject_malformed_constraints(self):
        g = Grid(2,2)
        mark = Mark(g.stencil((.2,.3)), (.04,.2))
        for args in (dict(ridge=0),dict(slope=-1),dict(bend=math.nan)):
            with self.assertRaises(ValueError):
                fit(g,[mark],**args)
        for bad in ([], [Mark((), (1.,1.))], [Mark(((g.size,1.),), (1.,1.))],
                    [Mark(mark.row,(math.inf,0))], [Mark(mark.row,(0,1),0)]):
            with self.assertRaises(ValueError):
                fit(g,bad)
        with self.assertRaises(ValueError):
            move(g.nodes(),[],1)

    def test_locked_angles_and_peak(self):
        for side in (1,-1):
            for x in (0,-side*.5,1,-1):
                self.assertEqual(middle_weight(x,.2,side),0)
            for y in (1,-1):
                self.assertEqual(middle_weight(side*.5,y,side),0)
            self.assertEqual(middle_weight(.5*side,0,side),1)
            self.assertEqual(middle_weight(.25*side,0,side), middle_weight(.75*side,0,side))
        with self.assertRaises(ValueError):
            middle_weight(1.1,0,1)
        with self.assertRaises(ValueError):
            middle_weight(0,0,0)


class Geometry(unittest.TestCase):
    def test_oriented_area_preserved_by_translation(self):
        g = Grid(3,2)
        rest = g.nodes()
        shifted = [(x+1.1,y-.23) for x,y in rest]
        self.assertAlmostEqual(weakest(g,rest,shifted).ratio,1)

    def test_other_diagonal_can_detect_a_concave_quad(self):
        g = Grid(1,1)
        # Both triangles sharing the (0,0) -> (.25,.25) diagonal stay positive.
        dent = [(0,0),(1,0),(0,1),(.25,.25)]
        self.assertAlmostEqual(weakest(g,g.nodes(),dent).ratio,-.5)

    def test_both_ends_positive_intermediate_degenerate(self):
        g = Grid(1,1)
        rest = g.nodes()
        opposite = [(1-x,1-y) for x,y in rest]
        self.assertEqual(weakest(g,opposite,opposite).ratio,1)
        result = weakest(g,rest,opposite)
        self.assertAlmostEqual(result.ratio,0)
        self.assertAlmostEqual(result.t,.5)

    def test_interior_inversion_with_off_center_minimum(self):
        g = Grid(1,1)
        end = [(-3*x,-y) for x,y in g.nodes()]
        # det = (1-4t)(1-2t) reaches its minimum at t=3/8.
        result = weakest(g,g.nodes(),end)
        self.assertAlmostEqual(result.t,.375)
        self.assertAlmostEqual(result.ratio,-.125)

    def test_flat_end_evaluated_without_polynomial_cancellation(self):
        g = Grid(1,1)
        flat = ((0,.5),(.08,.5),(0,.5),(.08,.5))
        result = weakest(g,g.nodes(),flat)
        self.assertEqual(result.t,1)
        self.assertEqual(result.ratio,0)

    def test_nonfinite_data_rejected_at_sampling_and_update(self):
        with self.assertRaises(ValueError):
            sample([(math.nan,0)], ((0,1),))
        with self.assertRaises(ValueError):
            move([(0,0)], [(math.inf,0)], 1.)

    def test_reject_wrong_size_and_non_finite_nodes(self):
        g = Grid(1,1)
        for bad in [g.nodes()[:-1], [(math.nan,0)]*4]:
            with self.assertRaises(ValueError):
                weakest(g,g.nodes(),bad)

    def test_visible_contour_changes_identity(self):
        rim = [(1,0),(0,1),(-1,0),(0,-1)]
        self.assertEqual(projected_support(rim,0,0),(1,1,0))
        x, edge, index = projected_support(rim,math.pi/2,0)
        self.assertAlmostEqual(x,0)
        self.assertAlmostEqual(edge,1)
        self.assertEqual(index,1)


class Example(unittest.TestCase):
    def test_probes_disjoint_locks_exact_and_probe_error_decreases(self):
        self.assertFalse(set(demo.TRAIN).intersection(demo.PROBE))
        info = demo.build()
        self.assertEqual(len(info['frames']),41)
        self.assertGreater(info['weakest'],.6)
        for frame in info['frames']:
            if frame['t'] <= 0 or frame['t'] == 1:
                self.assertEqual(frame['fit'],frame['base'])
            if frame['t'] in (.25,.50,.75):
                self.assertLess(frame['fitError'],frame['baseError']*.25)

    def test_viewer_contour_matches_drawn_section_at_every_angle(self):
        section = demo.cross_section()
        self.assertEqual(len(section['samples']), 91)
        self.assertEqual(section['samples'][0], dict(fixed=1., outer=1., index=0))
        self.assertEqual(section['samples'][60], dict(fixed=.5, outer=.82, index=4))
        self.assertEqual(section['samples'][90], dict(fixed=0., outer=.76, index=6))
        for degrees, row in enumerate(section['samples']):
            t = math.radians(degrees)
            edge = [x*math.cos(t) + z*math.sin(t) for x, z in section['points']]
            self.assertAlmostEqual(row['fixed'], edge[0], delta=6e-6)
            self.assertAlmostEqual(row['outer'], max(edge), delta=6e-6)
            self.assertEqual(row['index'], edge.index(max(edge)))

    def test_standalone_output_matches_checked_in_files(self):
        with TemporaryDirectory() as tmp:
            demo.write(Path(tmp))
            for name in ('comparison.svg','index.html'):
                self.assertEqual((Path(tmp)/name).read_bytes(),(demo.OUT/name).read_bytes())


if __name__ == '__main__':
    unittest.main()
