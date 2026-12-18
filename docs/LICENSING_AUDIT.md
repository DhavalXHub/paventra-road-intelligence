# Paventra licensing audit (YOLO / datasets / dependencies)

Prepared 2026-12-18. This is a technical review **for the project owner's decision, not legal advice**. Nothing in the
project was changed because of it: public CV stays disabled, the public and private images are unchanged, nothing is
committed or pushed. It complements `LICENSING_AND_DECISIONS.md` (not modified); section 2 records where the two
documents differ in detail (the original dataset, its Hugging Face conversion and the weights are listed separately).

How to read the evidence labels:
- **Verified this session** = read from the package metadata installed here, or from the live page named.
- **Taken from earlier project docs** = not re-checked now.
- **Not verified** = stated from general knowledge; confirm before relying on it.

---

## 0. Bottom line

| Question | Short answer |
|---|---|
| Is the current public demo (no YOLO) clean of the AGPL code and weights? | Yes. The public image has no `ultralytics` and no `.pt` file (container check recorded in `LICENSING_AND_DECISIONS.md` and enforced by Launch Gate check 9d). |
| Can the whole app stay private **and** use YOLO? | **Yes, if it is really private**: you run it yourself, on your own machine, for your own use or demos you operate, and you give nobody a copy and let nobody outside interact with it over a network. **No** if you put it on a public URL or hand out a copy, unless you accept AGPL for the whole app or buy an Ultralytics Enterprise License. |
| Biggest unresolved risk | The AGPL obligation reaches the **whole application**, not just the detector, according to Ultralytics' own stated position. A separate container or an ONNX export does not remove it. |
| RDD2022 licences (three different things) | **Original Figshare dataset: CC BY 4.0** (confirmed by the owner in the NLM Dataset Catalog; Figshare's own licence field still needs direct verification). **Hugging Face YOLO-format conversion: CC BY-SA 4.0.** **Third-party trained weights: AGPL-3.0**, as declared by their uploader, provenance unverified. Keep these three separate. See section 2. |

---

## 1. Ultralytics YOLOv8 and AGPL-3.0

**Where it is used (verified this session).** `ultralytics 8.4.118` and `ultralytics-thop 2.2.5` are both licensed
AGPL-3.0. `ml/inference/detector.py` imports `ultralytics` lazily when the model loads. Weights are
`ml/weights/rdd2022_yolov8n.pt` (6.25 MB, SHA-256 `d1c3536d…618a3e`, same file inside the private image).

**What Ultralytics says** (their licensing pages, summarised by search this session): YOLO code, models and
trained or fine-tuned weights are AGPL-3.0 by default. You must either open-source your **entire project** under
AGPL-3.0 or obtain a paid Enterprise License. They list SaaS products, internal business tools and embedded devices as
cases that need one. Compliance means releasing the complete corresponding source of the larger application, its
scripts and configuration, and where applicable the model weights.

**What the licence text itself says.** AGPL-3.0 section 13 requires a party that *modifies* the program and lets users
interact with it over a network to offer those users the corresponding source. Section 5/6 requires the same source
terms when a covered work is *conveyed* (given to someone). Whether an unmodified `import ultralytics` makes Paventra a
single "work based on" Ultralytics is **not settled by a court**. The Free Software Foundation's view and Ultralytics'
stated view are both that it does. Treat that as the working assumption.

**What does not remove the obligation (per Ultralytics' own statements and the licence structure):**
- Moving YOLO into a separate container or URL that the same web app calls.
- Exporting the model to ONNX (the exported weights are still derived from AGPL weights).
- Renaming files or hiding the library behind a wrapper.

**Scenario matrix**

| Scenario | YOLO in use? | AGPL consequence | Verdict |
|---|---|---|---|
| You run Paventra on your laptop for yourself and demonstrate it on your screen (current private mode) | Yes | No conveying, no outside network users: no source-sharing duty triggered. | **OK** |
| Public demo without YOLO (current public image) | No | Nothing AGPL is present or served. | **OK** |
| Public demo with YOLO on the Cloudflare URL | Yes | Outside users interact with it over a network: section 13 plus Ultralytics' position means offering the **full app source** under AGPL, or an Enterprise License. | **Not OK while source stays private** |
| Giving an examiner, friend or employer a zip, installer or Docker image of the YOLO build | Yes | That is conveying: the combined work must come with AGPL source and terms. | **Not OK while source stays private** |
| Public GitHub repo containing `ml/weights/*.pt` or code that imports `ultralytics` | Yes | You distribute AGPL weights, and the code is arguably derivative. | **Avoid.** Use the existing `public-showcase/` export, which excludes both. |
| Restricted demo that only you can reach (localhost, or tunnel with access control and no other users) | Yes | Same as the laptop case as long as nobody else interacts. | **Probably OK**, but any shared link or other user changes this. |
| Selling or commercially hosting the product | Yes | Enterprise License (paid) or replace the detector. | **Blocked at ₹0** |

**Options if you ever want public CV (none is approved or started):**
1. **Release the whole project under AGPL-3.0.** Free, legally clean. Costs: anyone can copy, fork and host it. Also requires swapping `react-leaflet` (section 3), since its Hippocratic licence is not AGPL-compatible.
2. **Replace the detector** with a permissively licensed one and retrain on RDD2022. Candidates to *check at decision time* (not verified here): YOLOX (reported Apache-2.0), RT-DETR implementations (reported Apache-2.0), torchvision detectors (BSD-3-Clause). Costs: training effort, GPU time, and the dataset licence question in section 2.
3. **Ultralytics Enterprise License.** Paid, so ruled out by the ₹0 budget.
4. **Keep CV private** (current state). Public demo stays on manual coordinator assessment.

---

## 2. RDD2022 dataset and the trained weights

**Three different artefacts, three different licence statements. Do not merge them.**

| Artefact | Licence | Status of the evidence |
|---|---|---|
| **Original RDD2022 dataset** (Figshare, DOI `10.6084/m9.figshare.21431547`) | **CC BY 4.0** (Creative Commons Attribution 4.0 International) | **Catalogue-confirmed** by the owner in the NLM Dataset Catalog. Figshare's own licence field has **not** been read directly (my fetch returned HTTP 403); it still needs direct verification. |
| **Hugging Face YOLO-format conversion** (`dronefreak/RDD2022`) | **CC BY-SA 4.0** | Declared by that conversion (the weights' model card quotes it: *"Share-alike data: the RDD2022 images are CC BY-SA 4.0"*). A conversion can carry different terms from the original; verify its dataset card before relying on it. |
| **Trained weights** (`dronefreak/rdd2022-yolov8n`, our `rdd2022_yolov8n.pt`) | **AGPL-3.0** | **As declared by the uploader**, not independently established. **Provenance is unverified** (see below). |

An earlier version of this audit treated all RDD2022 images as CC BY-SA 4.0 and flagged the project doc's CC BY 4.0 as wrong. That was too broad: the project doc's CC BY 4.0 matches the original Figshare record per the owner's catalogue check, and the CC BY-SA 4.0 statement belongs to a converted copy. `LICENSING_AND_DECISIONS.md` has **not** been modified.

Other statements read this session:
- The dataset authors' repository (`sekilab/RoadDamageDetector`) README says *"Images on this dataset are available under the Creative Commons Attribution-ShareAlike 4.0 International License (CC BY-SA 4.0)"* and asks users to cite the data. It refers to the dataset as published in that repository and its service, and the page does not say how that relates to the later Figshare release. It is a further reason to confirm the Figshare licence field directly. The repository's code is labelled MIT in the GitHub sidebar (the LICENSE file itself was not read); that covers code, not images.

**What this means here.**
- **Attribution (applies to every variant):** cite Arya et al., RDD2022 (arXiv:2209.08538) wherever the dataset, derived statistics (`bda/outputs/`) or the model are shown. The project already carries this in `THIRD_PARTY_NOTICES.txt`.
- **ShareAlike:** applies only if material under CC BY-SA 4.0 is adapted and redistributed. The weights' model card says they were trained on the Hugging Face conversion, so the CC BY-SA label travels with the data the weights actually came from, even if the original Figshare release is CC BY 4.0. Whether a trained model is "adapted material" of its training images is legally unsettled. Conservative reading: do not redistribute RDD2022 images (original or converted) and do not claim exclusive rights over anything derived from them.

**The weights file.**
- Third-party, from the Hugging Face user `dronefreak` (card read this session): licence metadata **AGPL-3.0** (declared by the uploader); base model Ultralytics YOLOv8; "dataset used to train": `dronefreak/RDD2022`. No extra restrictions are stated beyond AGPL-3.0 and the CC BY-SA note.
- **Provenance is unverified.** The project verifies a SHA-256 for **integrity** (the file is the one it was tested against), which says nothing about who trained it, on exactly what data, or whether the uploader had the right to publish it. You rely on a private individual's upload and their statements.
- Working terms for the weights: AGPL-3.0 as declared, plus RDD2022 attribution, plus the unresolved share-alike question above.

**Project data derived from RDD2022.** `bda/outputs/` holds aggregate statistics derived from the dataset (per `LICENSING_AND_DECISIONS.md`). Keep the citation (Arya et al., RDD2022, arXiv:2209.08538) and the attribution notice wherever those outputs are shown. I did not re-audit every file in the repository for stray dataset images.

---

## 3. Other third-party dependencies and model assets

**Python (installed metadata, verified this session)**

| Package | Licence | Note |
|---|---|---|
| `ultralytics`, `ultralytics-thop` | **AGPL-3.0** | The only copyleft packages in the dependency set. Only in the private (YOLO) image. |
| 25 other direct requirements (FastAPI, SQLAlchemy, Alembic, NumPy, pandas, SciPy, scikit-learn, Pillow, sentence-transformers, pypdf, uvicorn, httpx, …) | MIT, BSD-3, Apache-2.0, HPND-style | Compatible with any outcome. |
| `scikit-fuzzy` (fuzzy engine) | Package metadata **empty**. Upstream docs state **BSD-3-Clause** (project docs page, checked via search). | Fine; keep its copyright notice. |
| `opencv-python` | Apache-2.0 | The wheels bundle FFmpeg and other libraries under LGPL; fine for use, keep notices if you ever redistribute images. |
| `torch`, `torchvision` | Metadata empty for torch, "BSD" for torchvision | Upstream PyTorch is BSD-style (not verified this session). In both images. |
| `pgserver` | Metadata empty | Test-environment helper, not in `requirements.txt` and not in the images. Licence not checked. |

**npm (walked `node_modules`, verified this session)**

| Package | Licence | Note |
|---|---|---|
| `react-leaflet`, `@react-leaflet/core` | **Hippocratic-2.1** | Non-OSI "ethical source" licence with field-of-use restrictions. Incompatible with an AGPL release of the combined app. Notice is carried in `THIRD_PARTY_NOTICES.txt`. Removable by using `leaflet` (BSD-2-Clause) directly. |
| `leaflet` | BSD-2-Clause | Fine. |
| `lightningcss` (build tool, MPL-2.0), `caniuse-lite` (CC-BY-4.0 data) | Weak copyleft / attribution | Build-time only, not shipped in the served bundle. |
| everything else (about 130 packages) | MIT / ISC / BSD / Apache-2.0 | Fine. |

**Models and data**

| Asset | Licence | Note |
|---|---|---|
| `qwen2.5:3b-instruct` (Copilot LLM) | **`qwen-research`** (metadata verified this session) | The licence text was not fetched. My understanding (not verified): research and non-commercial evaluation only; commercial use needs a licence from Alibaba. Fine for a student portfolio demo; confirm before any commercial or monetised use. |
| `all-MiniLM-L6-v2` | Apache-2.0 | Taken from earlier project docs. |
| Default `LLM_MODEL` in the compose file (`llama-3.3-70b-versatile`) | Llama 3.3 community licence plus the hosting provider's terms | Only relevant if you configure an external provider; the free local Ollama path does not use it. |
| `knowledge/corpus/` FHWA-RD-99-147 PDF | US federal publication, public domain in the US | Taken from earlier docs. Keep the citation. |
| OpenStreetMap tiles and Nominatim | ODbL, plus usage policies | Keep the visible attribution; fine for light demo traffic only. |
| Google Identity Services, `unpkg.com` script, Cloudflare Quick Tunnel | Provider terms | The frontend loads Google's sign-in script and references `unpkg.com`. Quick Tunnels are intended for testing and carry no service guarantee (not verified). |

**Project-owned or unconfirmed assets**
- Paventra's own code has **no LICENSE file**, so default copyright (all rights reserved) applies. Nobody else may reuse it.
- `sample-test/` (7 road photographs): origin unconfirmed. Keep out of any public repository. They are used only as local test photographs and the real-CV tests read them.
- `logo/` (2 files, untracked): provenance not checked. Confirm you created them or have the right to use them.

---

## 4. Can the complete application legally remain private if YOLO is enabled?

**Yes in the narrow sense, no in the public sense.**
- AGPL-3.0 does **not** force you to publish source merely because you *use* the software privately. The duty arrives when you (a) convey a copy to someone, or (b) let other people interact with a modified or combined version over a network.
- So Paventra with YOLO may stay closed if it only ever runs for you, on your machine, with no copies given out and no outside users.
- The moment the YOLO-enabled build is on a public URL or in someone else's hands, Ultralytics' stated position is that the **whole application source** must be offered under AGPL-3.0, or an Enterprise License bought. That is the position to plan around; a court has not decided it.
- Independent of YOLO, enabling it publicly would also leave the RDD2022 share-alike question (section 2) and the Qwen research-licence question (section 3) open.

---

## 5. What I recommend you decide, in order (nothing is being done now)

1. **Keep the current split.** Public: no YOLO, manual coordinator assessment. Private: full YOLO. This is the only configuration that is clean today.
2. **Confirm the original RDD2022 licence directly on Figshare** (the Licence line on the record). The catalogue check says CC BY 4.0, which matches `LICENSING_AND_DECISIONS.md`. Separately, record the Hugging Face conversion (CC BY-SA 4.0) and the weights' AGPL-3.0 (declared, provenance unverified) as distinct rows when that document is next updated (not done yet, by instruction).
3. **Pick a long-term direction only if you want public CV:** release everything under AGPL (and drop `react-leaflet`), or replace the detector with a permissively licensed one and retrain.
4. **Optional, before publishing anything:** ask your college's IPR cell or a lawyer about (a) the AGPL reach on Paventra, (b) the share-alike effect on weights trained from CC BY-SA images. They are the two points a reviewer could dispute.

## 6. What I could not verify

- Figshare's own licence field on the RDD2022 record (HTTP 403 for me; CC BY 4.0 is catalogue-confirmed by the owner, not read from Figshare itself).
- The Hugging Face `dronefreak/RDD2022` dataset card (only the weights' model card's quotation of its licence was read), and who trained the weights and on exactly what data.
- The text of the `qwen-research` licence and Cloudflare's Quick Tunnel terms.
- The upstream licence of PyTorch and of the candidate replacement detectors (stated from general knowledge).
- Whether any RDD2022 image sits somewhere in the repository outside `ml/dataset/synthetic_samples/`.
- Anything about how a court would treat `import ultralytics` or weights derived from CC BY-SA images.

## 7. Sources used this session

- Ultralytics licensing pages (via search): https://www.ultralytics.com/licensing and https://www.ultralytics.com/blog/is-yolo-free-for-commercial-use
- RDD2022 authors' repository README: https://github.com/sekilab/RoadDamageDetector
- Weights model card: https://huggingface.co/dronefreak/rdd2022-yolov8n
- Qwen model card (licence metadata): https://huggingface.co/Qwen/Qwen2.5-3B-Instruct
- scikit-fuzzy licence page: https://scikit-fuzzy.readthedocs.io/en/stable/license.html
- Installed package metadata and `node_modules` licence fields on this machine.
