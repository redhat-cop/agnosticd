Role Name
=========

open-env-azure-delete-open-env

Role Description
================

Legacy / shared-subscription cleanup for ARO catalog items that still call this
role. Deletes openenv AD users, guid-scoped Azure resources via
``azure_openenv_cleanup_subscription`` (ARO + blockers + RG), and app
registrations.

For pooled subscription sandboxes prefer Sandbox API cleanup, or
``open-env-azure-remove-user-from-subscription`` for AgnosticD-owned pool
teardown. This role never deletes the entire subscription — only
``openenv-{{ guid }}``.

Requirements
------------

Collection         Version
------------------ -------
azure.azcollection 1.9.0
azure.rm           0.0.6

Requires Python 3.8+, ``azure-identity``, ``azure-mgmt-resource``,
``azure-mgmt-network``, ``requests``, ``azure-mgmt-redhatopenshift==1.4.0``
and ``azure-mgmt-core>=1.3.2,<2.0.0`` in the deployer execution environment.
Rebuild the EE before using this role; the bastion's config
``requirements_azure.txt`` does not supply module dependencies.
There is no Azure CLI fallback for ARO discovery or deletion.

The shared module and utilities live in ``ansible/library`` and
``ansible/module_utils``. Run the repository's playbooks from ``ansible/``;
external playbooks must add these directories to ``ANSIBLE_LIBRARY`` and
``ANSIBLE_MODULE_UTILS`` respectively.

An empty ``resource_groups`` list performs no work. Full-subscription cleanup
requires explicit ``full_subscription: true`` and cannot be combined with a
resource-group filter. ARO selection uses the cluster's owning RG; shared
subnet references do not authorize deleting another tenant's cluster.
NAT detachment is restricted to the requested RGs. Cross-scope network
blockers require separate operator cleanup; this role does not expand scope.

Role Variables
--------------

guid - the guid to use for the deployment
azure_subscription_id - subscription containing openenv-{{ guid }}
azure_user / azure_user_password / azure_tenant / azure_user_domain

License
-------

BSD

Author Information
------------------

prutledg@redhat.com
