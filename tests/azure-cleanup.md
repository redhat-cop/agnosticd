Azure cleanup offline tests
===========================

Run from the repository root:

```sh
python3 -m unittest discover -s tests/unit -p 'test_azure_openenv_cleanup.py'
ANSIBLE_LIBRARY="$PWD/ansible/library" \
ANSIBLE_MODULE_UTILS="$PWD/ansible/module_utils" \
ansible-playbook -i localhost, tests/integration/azure_cleanup_scope.yml
```

The unit suite mocks Azure clients. The integration playbook checks Ansible
module packaging, empty-scope no-op behavior, and rejection of implicit
subscription-wide deletion. It requires no Azure credentials and makes no
Azure calls. Neither suite validates a live Azure destroy or EE image build.
