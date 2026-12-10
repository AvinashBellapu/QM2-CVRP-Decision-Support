# Night Ops CVRP

Interactive single-depot capacitated vehicle-routing decision support. The solver and validation logic are in `engine/cvrp_core.py`; the Streamlit UI is in `app.py`.

## Run locally

1. Install Python 3.10 or newer.
2. Create and activate a project virtual environment:

   ```sh
   python -m venv .venv
   source .venv/bin/activate
   ```

   On Windows, activate with `.venv\Scripts\activate`.

3. Install app requirements and launch:

   ```sh
   python -m pip install -r requirements.txt
   streamlit run app.py
   ```

4. Upload a compatible standard EUC_2D `.vrp` file, or a CSV with `id`, `x`, `y`, `demand`, and `capacity` columns. For CSV, mark one depot with `is_depot` (`true`/`1`) or provide exactly one zero-demand depot row. The capacity value must be consistent across rows.

Uploads are processed in memory and retained in the Streamlit session. The application does not save uploaded files to disk.

## Tests

Run the engine and app-helper tests with:

```sh
python -m unittest discover -s tests -v
```

The app-helper tests execute the pure parsing/scenario helpers without importing Streamlit, Pandas, or Plotly.

## Solver behavior

The default plan uses seed 42 and a 30-second optimization limit. Distances use per-edge EUC_2D nearest-integer rounding. Scenario and sensitivity computations are explicit user actions and are separate from the benchmark plan.
