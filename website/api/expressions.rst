Expressions
===========

The expression language is written in parameters; these functions parse and evaluate it
outside a store.

.. automodule:: cosmovars.expr
   :members: parse, evaluate, rename_reference, Expression, ReferenceSpan

.. The two constants are defined in a private module, whose ``#:`` comments autodoc does
   not read for a re-exported name, so they are described here.

.. autodata:: cosmovars.expr.ALLOWED_FUNCTIONS

   Names of the functions an expression can call.

.. autodata:: cosmovars.expr.MATH_CONSTANTS

   Names of the mathematical constants an expression can use (``2 * pi``).
