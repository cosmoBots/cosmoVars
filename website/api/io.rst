Import and export
=================

.. automodule:: cosmovars.io
   :members: export, import_, format_for, Format

.. ``FORMATS`` and ``Mode`` are defined in a private module, whose ``#:`` comments
   autodoc does not read for a re-exported name, so they are described here.

.. autodata:: cosmovars.io.FORMATS
   :no-value:

   Every format by name (``json``, ``csv``…); each :class:`Format` says its file
   suffixes, its modes and the extra it needs, if any.

.. autodata:: cosmovars.io.Mode

   What a file holds: ``definitions`` round-trips the expressions; ``values`` exports
   the evaluated results only.
