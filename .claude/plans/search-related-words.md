# Search: a hand-kept list of related word forms

## Context
`demographics is destiny` misses the "Demography Is Destiny" and "Demography is Destiny Archive"
channels. The pg_search English stemmer gives `demographi` for demography and `demograph` for
demographics, so they never match. A short list makes each listed word also search its relatives,
as if the user had typed `or`.

## Changes
1. `alt2/search.py`: add the list and use it in `where()` only.
   - Groups of words; a typed word in a group searches every word of that group:
     ```
     demography demographic demographics     racism racist racists
     economy economic economics              nationalism nationalist nationalists
     history historic                        feminism feminist feminists
     academy academic                        terrorism terrorist terrorists
     strategy strategic                      zionism zionist zionists
     europe european europeans               communism communist communists
     jew jews jewish                         socialism socialist socialists
     censorship censored                     fascism fascist fascists
                                             journalism journalist journalists
     ```
   - Words that already share a stem (demographic, demographics) are not searched twice, which
     would count them double in the ranking.
   - Quoted terms and `-excluded` words are not expanded. Spelling correction is unaffected.
   - In `where()`: `for t in group for f in _forms(t)`. No new query, no change to `video.py`,
     ytac or the indexes.
2. `tests/test_search.py`: demographics finds a "Demography" row; quoted and excluded words are
   not expanded.

Left out: democracy/democratic (would match the Democratic Party) and germany/germanic.

## Verify
- Feature branch, draft PR, push to all three remotes, then `tests/run.sh` (`ytac_ac_test`).
- Freeze for user testing. After merge and deploy, check through the gunicorn socket that
  `/search?q=demographics+is+destiny` lists both Demography channels.
