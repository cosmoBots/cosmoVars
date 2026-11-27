Sessions
========

.. autoclass:: cosmovars.Session
   :inherited-members:

.. autoclass:: cosmovars.CommitReport

.. autoclass:: cosmovars.Conflict

.. autoclass:: cosmovars.Diff

.. ``OnConflict`` is defined in a private module, whose ``#:`` comments autodoc does not
   read for a re-exported name, so it is described here.

.. autodata:: cosmovars.OnConflict

   What to do when a change meets another one on the same thing (in ``commit()``,
   ``revert()``, ``promote()``, ``update_mount()`` and ``cosmovars.io.import_()``):
   ``"fail"`` raises :class:`~cosmovars.ConflictError`, ``"ours"`` keeps this change and
   ``"theirs"`` keeps the other one.
