This edit targets the MAIN checkout of the repository this session has a worktree for:

    {path}

Your worktree is {worktree}.

The main checkout is on whatever branch another session left it on,
so the edit would land there and nothing would error
([ai-config#1765](https://github.com/Morrison-Lab/ai-config/issues/1765)).
Make the same edit at:

    {suggested}

To edit the main checkout on purpose,
the person sets `ALLOW_MAIN_CHECKOUT_EDIT=1` in the session environment.
