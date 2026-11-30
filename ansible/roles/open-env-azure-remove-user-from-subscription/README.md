Role Name
=========

open-env-azure-remove-user-from-subscription

Role Description
================

This role does the following:
- Revokes user access and applies a temporary deny-creation policy
- Pre-cleans Recovery Services / Azure DevOps blockers
- Runs hardened Azure cleanup via ``azure_openenv_cleanup_subscription``
  (ARO + NAT teardown, AIServices/Resource Mover blockers, topo-sorted RGs)
- Clears subscription tags

Pool ``/release`` is **not** called here — Sandbox API owns that (standalone
``clean_sub`` is the only ops exception).

Requirements
------------

Collection         Version
------------------ -------
azure.azcollection 1.12.0
azure.rm           0.0.6

Python 3.8+ packages (deployer execution environment): azure-identity,
azure-mgmt-resource, azure-mgmt-network, requests,
``azure-mgmt-redhatopenshift==1.4.0`` and ``azure-mgmt-core>=1.3.2,<2.0.0``.
Rebuild the EE before use; there is no ARO CLI fallback. Bastion requirements
do not install packages into the deployer EE.

The module lives in ``ansible/library`` with shared utilities in
``ansible/module_utils``. External playbooks must add these directories to
``ANSIBLE_LIBRARY`` and ``ANSIBLE_MODULE_UTILS`` respectively.
This role explicitly sets ``full_subscription: true``. Scoped callers must
pass ``resource_groups`` instead; an empty list is a no-op.

The deny policy permits subnet updates needed for NAT detachment. RBAC
revocation remains the primary control on user writes during cleanup.
Cleanup makes at most two passes and fails if final RG/ARO discovery fails
or non-ignored resources remain. VisualStudioOnline deletion errors are
best-effort and remain visible in the returned messages. Failed cleanup
retains the deny policy and allocation tags for investigation and retry.

Role Variables
--------------

guid - the guid to use for the deployment
requester_email - an email address to invite
az_pool_id / azure_pool_api_secret / az_function_show - pool lookup (show only; no release)

License
-------

BSD

Author Information
------------------
prutledg@redhat.com
hmourad@redhat.com
