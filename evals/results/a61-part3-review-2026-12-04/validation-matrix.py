import json
from backend.tests.test_repeat_write_approval import direct,attached,specialist,batch,errors,approval_needed,UNSET
rows=[]
for build in [direct,attached,specialist,batch]:
 for approval in [False,None,UNSET,True,1,"true"]:
  found=errors(build(approval=approval));needs=any("needs approval: true" in e for e in found)
  assert needs == (approval is not True),(build.__name__,repr(approval),found)
  rows.append({"shape":build.__name__,"approval":repr(approval) if approval is not UNSET else "unset","approval_error":needs,"errors":found})
# Existing is_write_node classification must cover every adapter write.
for kind,config in [("tool_http",{"method":"DELETE"}),("tool_email",{}),("tool_jira",{"operation":"comment"}),("tool_confluence",{"operation":"create_page"}),("tool_github",{"operation":"create_issue"})]:
 for approval in [False,True]:
  w=direct(approval=approval);n=next(n for n in w["nodes"] if n["id"]=="send");n["type"]=kind;n["config"].pop("method");n["config"].update(config)
  found=errors(w);assert (approval_needed("send") in found) == (not approval),(kind,approval,found)
  rows.append({"adapter":kind,"approval":approval,"errors":found})
print(json.dumps(rows,indent=2))
