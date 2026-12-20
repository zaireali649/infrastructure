import copy
import os
import unittest
from unittest import mock

import lifecycle as target

LEGACY={'ID':'ExpireHermesDailyBackupsAfter30Days','Status':'Enabled','Filter':{'Prefix':'profiles/default/'},'Expiration':{'Days':30},'NoncurrentVersionExpiration':{'NoncurrentDays':7}}
CONTEXT={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'zaireali649/infrastructure','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REF':'refs/heads/main','GITHUB_WORKFLOW':'Hermes backup lifecycle'}

class Client:
 def __init__(self):
  self.rules=[copy.deepcopy(LEGACY)];self.writes=[];self.reads=0;self.drift=False
 def get_bucket_versioning(self,**kwargs):return {'Status':'Enabled'}
 def get_bucket_lifecycle_configuration(self,**kwargs):
  self.reads+=1
  rows=copy.deepcopy(self.rules)
  if self.drift and self.reads>1:rows.append({'ID':'concurrent-rule','Status':'Disabled','Filter':{'Prefix':'other/'}})
  return {'Rules':rows,'TransitionDefaultMinimumObjectSize':'varies_by_storage_class'}
 def put_bucket_lifecycle_configuration(self,**kwargs):
  self.writes.append(copy.deepcopy(kwargs));self.rules=copy.deepcopy(kwargs['LifecycleConfiguration']['Rules'])
  return {'ResponseMetadata':{'HTTPStatusCode':200}}

class LifecycleTests(unittest.TestCase):
 def setUp(self):self.s3=Client();self.sts=mock.Mock();self.sts.get_caller_identity.return_value={'Account':target.ACCOUNT}
 def run_policy(self,apply=True,context=None):return target.execute(self.s3,self.sts,apply=apply,context=CONTEXT if context is None else context)
 def test_only_noncurrent_restic_rule_added_and_existing_settings_preserved(self):
  result=self.run_policy();self.assertTrue(result['applied']);self.assertTrue(result['verified']);self.assertEqual(len(self.s3.writes),1)
  write=self.s3.writes[0];self.assertEqual(write['Bucket'],target.BUCKET);self.assertEqual(write['ExpectedBucketOwner'],target.ACCOUNT)
  self.assertEqual(write['TransitionDefaultMinimumObjectSize'],'varies_by_storage_class')
  self.assertEqual(write['LifecycleConfiguration']['Rules'],[LEGACY,target.RULE]);self.assertNotIn('Expiration',target.RULE);self.assertNotIn('Transitions',target.RULE)
 def test_dry_run_makes_no_write(self):
  result=self.run_policy(apply=False,context={});self.assertFalse(result['applied']);self.assertEqual(self.s3.writes,[])
 def test_apply_refuses_local_or_wrong_workflow_branch_and_repo(self):
  for context in [{},dict(CONTEXT,GITHUB_REF='refs/heads/other'),dict(CONTEXT,GITHUB_REPOSITORY='another/repo'),dict(CONTEXT,GITHUB_EVENT_NAME='pull_request')]:
   with self.subTest(context=context):
    with self.assertRaises(RuntimeError):self.run_policy(context=context)
    self.assertEqual(self.s3.writes,[])
 def test_wrong_account_refused_before_write(self):
  self.sts.get_caller_identity.return_value={'Account':'111111111111'}
  with self.assertRaises(RuntimeError):self.run_policy()
  self.assertEqual(self.s3.writes,[])
 def test_current_object_expiration_overlapping_repository_refused(self):
  for filter_value in [{},{'Prefix':'restic/'},{'Prefix':'restic/default/data/'},{'Tag':{'Key':'k','Value':'v'}}]:
   self.s3.rules=[{'ID':'unsafe','Status':'Enabled','Filter':filter_value,'Expiration':{'Days':7}}]
   with self.assertRaises(RuntimeError):self.run_policy()
   self.assertEqual(self.s3.writes,[])
 def test_rule_id_collision_refused(self):
  self.s3.rules.append(dict(target.RULE,Filter={'Prefix':'another-project/'}))
  with self.assertRaises(RuntimeError):self.run_policy()
  self.assertEqual(self.s3.writes,[])
 def test_concurrent_config_change_refused(self):
  self.s3.drift=True
  with self.assertRaises(RuntimeError):self.run_policy()
  self.assertEqual(self.s3.writes,[])
 def test_already_installed_is_idempotent(self):
  self.s3.rules.append(copy.deepcopy(target.RULE));result=self.run_policy();self.assertTrue(result['verified']);self.assertFalse(result['changed']);self.assertEqual(self.s3.writes,[])
 def test_bucket_versioning_required(self):
  self.s3.get_bucket_versioning=lambda **kwargs:{'Status':'Suspended'}
  with self.assertRaises(RuntimeError):self.run_policy()
  self.assertEqual(self.s3.writes,[])
 def test_bad_post_write_readback_not_accepted(self):
  real=self.s3.put_bucket_lifecycle_configuration
  def bad(**kwargs):
   result=real(**kwargs);self.s3.rules[0]['Expiration']={'Days':2};return result
  self.s3.put_bucket_lifecycle_configuration=bad
  with self.assertRaises(RuntimeError):self.run_policy()

if __name__=='__main__':unittest.main()
