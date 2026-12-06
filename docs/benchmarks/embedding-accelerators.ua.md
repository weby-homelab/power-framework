# Бенчмарк прискорювачів BGE-M3 ONNX: Intel Iris Xe iGPU проти CPU

> **Межа доказів:** Ці вимірювання виконано на одному конкретному Linux-хості (`i7-1165G7` + TigerLake-LP GT2 Intel Iris Xe Graphics) на синтетичних чанках без даних користувача (`scripts/benchmark_embed_accelerators.py`). Вони не гарантують однакового прискорення або профілю пам'яті на іншому обладнанні, драйверах чи корпусі нотаток.

## Тестовий стенд

- **CPU:** 11th Gen Intel Core i7-1165G7 (4 ядра / 8 потоків, до 4.7 ГГц)
- **iGPU:** Intel Corporation TigerLake-LP GT2 [Iris Xe Graphics] (96 EU, до 1300 МГц, `/dev/dri/renderD128`, vendor `0x8086`)
- **Платформа:** `Linux-7.0.0-44-generic-x86_64-with-glibc2.43`, Python `3.13.14`
- **Середовище:** `onnxruntime-openvino` `1.24.1`, `intel-opencl-icd` `26.05.37020.3-1`, `threads=4` (обмеження 50% CPU)
- **Модель:** `aapot/bge-m3-onnx@76a603396f5eb9f03ed51bbab8f4893fcea7b2fe` (1024-вимірні dense-вектори, `batch_size=8`)

## 1. Відтворюваний бенчмарк зі змішаною довжиною (32 синтетичні чанки, `seed=42`)

Результат запуску `scripts/benchmark_embed_accelerators.py --chunks 32 --batch-size 8 --threads 4 --markdown`:

| Варіант | Прив'язаний провайдер | Init (с) | Warmup (с) | Run (с) | Швидкість (ch/s) | Прискорення vs ORT CPU | Min Cosine vs FP32 | Mean Cosine vs FP32 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ORT CPU (базовий, несортований) | `CPUExecutionProvider` | 0.82 | 8.61 | 37.85 | **0.85** | 1.00× | 1.000000 | 1.000000 |
| OpenVINO CPU (4 thr, sorted+bucket64) | `OpenVINOExecutionProvider` | 0.72 | 7.99 | 24.46 | **1.31** | **1.55×** | 1.000000 | 1.000000 |
| OpenVINO GPU (legacy, несортований) | `OpenVINOExecutionProvider` | 1.68 | 2.20 | 7.91 | **4.05** | **4.79×** | 0.999740 | 0.999931 |
| OpenVINO GPU (`FP16`+`cache_dir`+sorted+bucket64) | `OpenVINOExecutionProvider` | 2.16 | 2.04 | 5.97 | **5.36** | **6.34×** | 0.999740 | 0.999931 |

### Що виправлено й автоматизовано у `v3.7.17`

1. **OpenVINO GPU типово використовує `FP16` + постійний кеш ядер:** Якщо не перевизначено через `POWER_OPENVINO_PRECISION` або `POWER_OPENVINO_CACHE_DIR`, GPU-цілі OpenVINO автоматично передають `precision="FP16"` і `cache_dir="$XDG_CACHE_HOME/power-framework/openvino"`. На Iris Xe `FP16` зберігає точність векторів (`mean cosine = 0.999931`, `min cosine = 0.999740` відносно FP32 CPU), суттєво прискорюючи інференс.
2. **Сортування батчів за довжиною + бакетний padding (`POWER_EMBED_PAD_MULTIPLE=64`):** `BGEM3OnnxManager.embed_batch`, `BGEM3Reranker.rerank` і `index_sync._embed_and_store` стабільно групують тексти за довжиною (повертаючи результати у вихідному порядку) та вирівнюють padding до кратних 64 токенів, щоб GPU повторно використовував скомпільовані OpenVINO-ядра.
3. **Крос-серверний автовибір у режимі `auto`:**
   - `auto` перевіряє пріоритет `CUDAExecutionProvider` → `ROCMExecutionProvider` → `OpenVINOExecutionProvider` → `DmlExecutionProvider` → `CPUExecutionProvider`.
   - Якщо в режимі `auto` обрано `OpenVINOExecutionProvider` і `POWER_EMBED_DEVICE_TYPE` не задано, на Linux перевіряється доступність `/dev/dri/renderD*` та Intel PCI vendor `0x8086` (`/sys/class/drm/renderD*/device/vendor`): хости з доступним Intel GPU отримують `device_type="GPU"` (`FP16` + кеш), а CPU-сервери чи контейнери без Intel `/dev/dri` автоматично отримують `device_type="CPU"` з обмеженим `num_of_threads`.
   - Якщо ініціалізація `InferenceSession` на OpenVINO `GPU` завершується помилкою в режимі `auto`, `create_onnx_session` автоматично перемикається на OpenVINO `CPU`, а далі на `CPUExecutionProvider` (тоді як явний `POWER_EMBED_DEVICE=openvino` лишається строго fail-closed).

## 2. Перевірка на 16 чанках та температурна поведінка SoC

Попередній 16-чанковий замір на тому самому хості (`batch_size=8`, `threads=4`, `task-59`):

| Конфігурація | Час (с) | Пропускна здатність | `TCPU` до → після |
| --- | ---: | ---: | ---: |
| ORT CPU (`CPUExecutionProvider`, 4 потоки) | 13.06 с | 1.22 ch/s | 89 → 85°C |
| OpenVINO CPU (`device_type=CPU`, 4 потоки) | 11.08 с | 1.44 ch/s | 85 → 90°C |
| OpenVINO Iris Xe GPU (`device_type=GPU`, базовий) | 3.30 с | 4.85 ch/s | 77 → 87°C |
| OpenVINO Iris Xe GPU (`FP16`, змінна довжина) | 2.80 с | 5.72 ch/s | 85 → 87°C |
| OpenVINO Iris Xe GPU (`FP16`, фіксована довжина) | 2.14 с | 7.49 ch/s | 90 → 91°C |

**Примітка щодо нагріву SoC:** На мобільних/SoC-процесорах Intel (`i7-1165G7`) ядра CPU та iGPU Iris Xe розташовані на одному кристалі зі спільним датчиком `TCPU`. Пікові температури під тривалим навантаженням однакові (~85–91°C), але завдяки прискоренню у **4.0×–6.3×** Iris Xe скорочує тривалість теплового навантаження у стільки ж разів і залишає ядра CPU вільними.

## Як відтворити на своєму сервері

Передумова: заздалегідь кешуйте зафіксований snapshot `aapot/bge-m3-onnx` у локальному кеші Hugging Face (наприклад, через попередній `power sync`), оскільки цей офлайн-бенчмарк ніколи не завантажує моделі.

```bash
POWER_EGRESS_POLICY=deny POWER_MODEL_OFFLINE=1 \
  python scripts/benchmark_embed_accelerators.py --chunks 32 --batch-size 8 --markdown
```
