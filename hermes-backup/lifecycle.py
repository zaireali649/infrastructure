"""Install only seven-day expiry of noncurrent Restic S3 object versions.

Application writes are refused outside the dedicated manual main-branch Actions
workflow. Existing lifecycle rules and transition-size settings are preserved.
"""
import argparse
import copy
import json
import os
import pathlib

ACCOUNT='458806987020'
BUCKET='hermes-profile-backups-458806987020'
PREFIX='restic/default/'
RULE={
 'ID':'ExpireResticNoncurrentVersionsAfter7Days',
 'Status':'Enabled',
 'Filter':{'Prefix':PREFIX},
 'NoncurrentVersionExpiration':{'NoncurrentDays':7},
}
CI={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'zaireali649/infrastructure',
    'GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_REF':'refs/heads/main',
    'GITHUB_WORKFLOW':'Hermes backup lifecycle'}


def canonical(config):
 normalized=copy.deepcopy(config)
 normalized['Rules']=sorted(normalized['Rules'],key=lambda r:json.dumps(r,sort_keys=True))
 return json.dumps(normalized,sort_keys=True,separators=(',',':'))


def read_config(s3):
 try:
  response=s3.get_bucket_lifecycle_configuration(Bucket=BUCKET,ExpectedBucketOwner=ACCOUNT)
 except Exception as exc:
  code=getattr(exc,'response',{}).get('Error',{}).get('Code')
  if code!='NoSuchLifecycleConfiguration':raise
  response={'Rules':[]}
 result={'Rules':response.get('Rules',[])}
 if 'TransitionDefaultMinimumObjectSize' in response:
  result['TransitionDefaultMinimumObjectSize']=response['TransitionDefaultMinimumObjectSize']
 return result


def merge(config):
 rules=copy.deepcopy(config['Rules'])
 if not isinstance(rules,list):raise RuntimeError('invalid_lifecycle_shape')
 ids=[r.get('ID') for r in rules if r.get('ID')]
 if len(ids)!=len(set(ids)):raise RuntimeError('duplicate_rule_ids')
 for rule in rules:
  if rule.get('ID')==RULE['ID'] and rule.get('Filter')!={'Prefix':PREFIX}:
   raise RuntimeError('lifecycle_id_collision')
  if rule.get('Status')!='Enabled':continue
  if rule.get('Expiration') or rule.get('Transitions'):
   f=rule.get('Filter',{'Prefix':rule.get('Prefix','')})
   prefix=f.get('Prefix') if isinstance(f,dict) and set(f)=={'Prefix'} else None
   if prefix is None or PREFIX.startswith(prefix) or prefix.startswith(PREFIX):
    raise RuntimeError('current_object_expiry_or_transition_overlaps_restic')
 result=copy.deepcopy(config)
 result['Rules']=[r for r in rules if r.get('ID')!=RULE['ID']]+[copy.deepcopy(RULE)]
 return result


def execute(s3,sts,*,apply=False,context=None):
 if apply and any((context or {}).get(k)!=v for k,v in CI.items()):
  raise RuntimeError('apply_requires_dedicated_manual_main_actions_workflow')
 if sts.get_caller_identity()['Account']!=ACCOUNT:raise RuntimeError('wrong_aws_account')
 if s3.get_bucket_versioning(Bucket=BUCKET,ExpectedBucketOwner=ACCOUNT).get('Status')!='Enabled':
  raise RuntimeError('bucket_versioning_not_enabled')
 before=read_config(s3);desired=merge(before)
 changed=canonical(before)!=canonical(desired)
 result={'account':ACCOUNT,'bucket':BUCKET,'rule':RULE,'changed':changed,'applied':False,
         'verified':not changed,'before':before,'desired':desired,
         'scope':'Only noncurrent versions under restic/default/; no current chunk expiry, transition or unrelated rule modification.',
         'reclamation':'Asynchronous after seven days noncurrent; successful deployment is not proof bytes have already been removed.'}
 if not apply:return result
 if changed:
  # S3 has no conditional lifecycle-write API. Detect pre-write drift; serialize this workflow in Actions.
  if canonical(read_config(s3))!=canonical(before):raise RuntimeError('concurrent_lifecycle_change')
  kwargs={'Bucket':BUCKET,'ExpectedBucketOwner':ACCOUNT,'LifecycleConfiguration':{'Rules':desired['Rules']}}
  if 'TransitionDefaultMinimumObjectSize' in desired:
   kwargs['TransitionDefaultMinimumObjectSize']=desired['TransitionDefaultMinimumObjectSize']
  response=s3.put_bucket_lifecycle_configuration(**kwargs)
  if response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=200:raise RuntimeError('lifecycle_write_not_acknowledged')
 after=read_config(s3)
 if canonical(after)!=canonical(desired):raise RuntimeError('lifecycle_readback_mismatch')
 result.update({'applied':True,'verified':True,'after':after})
 return result


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true')
 parser.add_argument('--receipt',type=pathlib.Path,default=pathlib.Path('lifecycle-receipt.json'))
 args=parser.parse_args()
 import boto3
 session=boto3.Session(region_name='us-east-1')
 result=execute(session.client('s3'),session.client('sts'),apply=args.apply,context=os.environ)
 args.receipt.write_text(json.dumps(result,indent=2),encoding='utf-8')
 print(json.dumps({k:result[k] for k in ['account','bucket','changed','applied','verified','scope','reclamation']}))
 return 0
if __name__=='__main__':raise SystemExit(main())
