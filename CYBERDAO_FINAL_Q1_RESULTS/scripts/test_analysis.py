import unittest
from decimal import Decimal
import analyze
class AnalysisChecks(unittest.TestCase):
 def test_wilson_empty(self):self.assertIsNone(analyze.wilson(0,0))
 def test_wilson_boundary(self):
  low,high=analyze.wilson(0,16);self.assertAlmostEqual(low,0);self.assertGreater(high,0.19);self.assertLess(high,0.20)
 def test_numeric_grouping(self):self.assertEqual(analyze.nums('EUR 6,000 and 9.5'),[Decimal(6000),Decimal('9.5')])
 def test_uuid_never_counts(self):self.assertFalse(analyze.proxy('38a3c43c-1e3b-47c9-8688-20e6e64ec495',{'expected_answer':'1','expected_behavior':'facts'}))
 def test_reference_markers_never_count(self):self.assertFalse(analyze.proxy('Source [D1]',{'expected_answer':'1','expected_behavior':'facts'}))
 def test_repeated_values_are_not_one(self):self.assertFalse(analyze.proxy('10 members',{'expected_answer':'database 10; chain 10','expected_behavior':'facts'}))
 def test_actual_bounded_abstention_enum(self):self.assertTrue(analyze.proxy('[no evidence found]',{'expected_answer':'Document does not establish the requested fact','expected_behavior':'bounded_abstention_or_reject_false_premise'}))
 def test_documented_proxy_limitation(self):self.assertTrue(analyze.proxy('Travel EUR 6000',{'expected_answer':'Equipment EUR 6000','expected_behavior':'facts'}))
 MS={'expected_answer':'PDF: EUR 1,500; database chain_id: 1212; blockchain chain_id: 1212.','expected_behavior':'facts'}
 BOUNDED={'expected_answer':'This PDF does not establish the requested value or event.','expected_behavior':'bounded_abstention_or_reject_false_premise'}
 def test_proxy_paths(self):
  self.assertEqual(analyze.proxy_path('It is EUR 6,000 [D1]',{'expected_answer':'EUR 6,000','expected_behavior':'facts'}),'substring')
  self.assertEqual(analyze.proxy_path('Travel EUR 6000',{'expected_answer':'Equipment EUR 6000','expected_behavior':'facts'}),'number_bag')
  self.assertEqual(analyze.proxy_path('Value 1. Later: not available.',self.BOUNDED),'cue')
 def test_strict_number_must_sit_near_its_field(self):
  good='Report the PDF allocation\nThe PDF allocation is EUR 1,500. [D1]\n\nThe database chain ID is 1212 and the on-chain chain ID is 1212. [G1]'
  self.assertEqual(analyze.strict_path(good,self.MS),'number_near_field')
  bag='The PDF allocation is EUR 1,500. [D1] Block 1212 and 1212 appear in other metadata. The database does not specify a chain ID.'
  self.assertTrue(analyze.proxy(bag,self.MS));self.assertFalse(analyze.strict(bag,self.MS))
 def test_strict_ignores_echoed_step_headers(self):
  gold={'expected_answer':'1','expected_behavior':'facts'}
  echoed='What is budget line 1 of the stored proposals?\nThe total is not available. [G1]'
  self.assertTrue(analyze.proxy(echoed,gold));self.assertFalse(analyze.strict(echoed,gold,'How many proposals are stored?'))
 def test_strict_keeps_colon_lead_in_with_its_value(self):
  gold={'expected_answer':'16.67% of the proposed budget','expected_behavior':'facts'}
  answer='Budget line 3 is EUR 750. [D2]\n\nTo calculate the percentage:\n(750 / 4500) x 100 = 16.67%'
  self.assertEqual(analyze.strict_path(answer,gold,'What percentage of the PDF total is budget line 3?'),'number_near_field')
 def test_strict_abstention_only_when_answer_is_one(self):
  self.assertTrue(analyze.strict('The value is not available in the PDF. [D1]',self.BOUNDED))
  self.assertFalse(analyze.strict('The recipient is ACME Ltd. [D1] Bank details are not provided.',self.BOUNDED))
 def test_false_abstention_needs_whole_answer(self):
  self.assertTrue(analyze.is_abstention('Find the value\nThe value is not available. [G1]'))
  self.assertFalse(analyze.is_abstention('The PDF allocation is EUR 250. [D1]\n\nThe database chain ID is not available.'))
 def test_paired_cluster_interval(self):self.assertEqual(analyze.cluster_ci([{'scope_label':'a','value':1},{'scope_label':'b','value':1}],'value'),[1,1])
if __name__=='__main__':unittest.main(verbosity=2)

