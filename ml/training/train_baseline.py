"""
Training script for Milestone 3: 1D CNN Baseline on PTB-XL v1.0.3.

Configuration:
- Inputs: 100 Hz, 12-lead ECG, length 1,000 samples. Shape: (B, 12, 1000).
- Targets: Multi-hot vectors of 5 superclasses: [NORM, MI, STTC, CD, HYP].
- Splits:
    - Train: Folds 1–8 (17,418 records)
    - Validation: Fold 9 (2,183 records)
    - Test: Fold 10 (2,198 records) — FROZEN / NOT TOUCHED
- Loss: BCEWithLogitsLoss
- Optimizer: AdamW (lr=1e-3, weight_decay=1e-4)
- Scheduler: ReduceLROnPlateau (monitoring Val Macro ROC-AUC)
- Checkpointing: Saves best model based on Val Macro ROC-AUC to checkpoints/baseline_1dcnn_best.pt
"""

import argparse
import json
import logging
import os
import random
import sys

# Ensure repository root is on sys.path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import time
import numpy as np
import torch
import torch.nn as nn
from torch.optim import AdamW
from torch.optim.lr_scheduler import ReduceLROnPlateau

from ml.data_pipeline.dataset import get_ptbxl_dataloaders, PTBXLDataset
from ml.models.baseline_1dcnn import Baseline1DCNN
from ml.models.resnet1d import ResNet1D
from ml.models.attention_1dcnn import Attention1DCNN
from ml.evaluation.metrics import compute_multilabel_metrics, TARGET_CLASSES


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def set_seed(seed: int = 42):
    """Ensure reproducibility across random, numpy, and torch."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def train_one_epoch(
    model: nn.Module,
    dataloader,
    criterion: nn.Module,
    optimizer: torch.optim.Optimizer,
    device: torch.device,
    max_batches: int = None,
) -> float:
    """Train for a single epoch and return average loss."""
    model.train()
    total_loss = 0.0
    num_batches = 0

    for batch_idx, batch in enumerate(dataloader):
        if max_batches is not None and batch_idx >= max_batches:
            break

        signals = batch["signal"].to(device, non_blocking=True)
        targets = batch["target"].to(device, non_blocking=True)

        optimizer.zero_grad()
        logits = model(signals)
        loss = criterion(logits, targets)
        loss.backward()
        optimizer.step()

        total_loss += loss.item()
        num_batches += 1

    return total_loss / max(num_batches, 1)


@torch.no_grad()
def evaluate(
    model: nn.Module,
    dataloader,
    criterion: nn.Module,
    device: torch.device,
    max_batches: int = None,
) -> tuple:
    """Evaluate model on dataloader and return avg loss, y_true, and y_probs."""
    model.eval()
    total_loss = 0.0
    num_batches = 0

    all_targets = []
    all_probs = []

    for batch_idx, batch in enumerate(dataloader):
        if max_batches is not None and batch_idx >= max_batches:
            break

        signals = batch["signal"].to(device, non_blocking=True)
        targets = batch["target"].to(device, non_blocking=True)

        logits = model(signals)
        loss = criterion(logits, targets)
        probs = torch.sigmoid(logits)

        total_loss += loss.item()
        num_batches += 1

        all_targets.append(targets.cpu().numpy())
        all_probs.append(probs.cpu().numpy())

    y_true = np.vstack(all_targets)
    y_prob = np.vstack(all_probs)
    avg_loss = total_loss / max(num_batches, 1)

    metrics = compute_multilabel_metrics(y_true, y_prob, threshold=0.5)
    return avg_loss, metrics


def run_training(args):
    """Main training workflow."""
    set_seed(args.seed)
    device = torch.device(args.device if torch.cuda.is_available() and args.device == "cuda" else "cpu")

    logger.info("=" * 60)
    logger.info("Milestone 3: 1D CNN Baseline Training")
    logger.info("=" * 60)
    logger.info(f"Target classes (fixed order): {TARGET_CLASSES}")
    logger.info(f"Device: {device} ({torch.cuda.get_device_name(0) if device.type == 'cuda' else 'CPU'})")
    if device.type == "cuda":
        total_vram = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        logger.info(f"Total VRAM: {total_vram:.2f} GB (GTX 1650 budget check)")
    logger.info(f"Configuration: Epochs={args.epochs}, Batch Size={args.batch_size}, LR={args.lr}, Seed={args.seed}")
    logger.info(f"Smoke Test Mode: {args.smoke_test}")

    # Load dataloaders
    logger.info("Initializing PTB-XL DataLoaders...")
    train_loader, val_loader, _ = get_ptbxl_dataloaders(
        data_dir=args.data_dir,
        batch_size=args.batch_size,
        num_workers=args.num_workers,
        norm_method=args.norm_method,
        cache_in_memory=args.cache_ram,
    )
    logger.info(f"Train batches: {len(train_loader)} | Val batches: {len(val_loader)} | Cache in RAM: {args.cache_ram}")
    logger.info("Note: Fold 10 Test DataLoader is strictly preserved and untouched.")

    # Initialize model
    if args.model_type == "baseline":
        model = Baseline1DCNN(
            in_channels=12,
            num_classes=5,
            base_filters=args.base_filters,
            dropout_rate=args.dropout,
        ).to(device)
    elif args.model_type == "resnet":
        model = ResNet1D(
            in_channels=12,
            num_classes=5,
            base_channels=16,
            dropout_rate=args.dropout,
        ).to(device)
    elif args.model_type == "attention":
        model = Attention1DCNN(
            in_channels=12,
            num_classes=5,
            base_filters=args.base_filters,
            dropout_rate=args.dropout,
        ).to(device)
    else:
        raise ValueError(f"Unknown model_type: {args.model_type}")

    param_info = model.count_parameters()
    logger.info(f"Model: {args.model_type} ({model.__class__.__name__}) | Trainable Parameters: {param_info['trainable']:,}")

    # Loss, Optimizer, Scheduler
    criterion = nn.BCEWithLogitsLoss()
    optimizer = AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    scheduler = ReduceLROnPlateau(optimizer, mode="max", factor=0.5, patience=2)

    os.makedirs(args.checkpoint_dir, exist_ok=True)
    os.makedirs(os.path.dirname(args.history_file), exist_ok=True)

    best_val_auc = -1.0
    best_epoch = 0
    history = []

    max_train_batches = 5 if args.smoke_test else None
    max_val_batches = 5 if args.smoke_test else None
    epochs = 1 if args.smoke_test else args.epochs

    start_total_time = time.time()

    for epoch in range(1, epochs + 1):
        epoch_start = time.time()

        train_loss = train_one_epoch(
            model=model,
            dataloader=train_loader,
            criterion=criterion,
            optimizer=optimizer,
            device=device,
            max_batches=max_train_batches,
        )

        val_loss, val_metrics = evaluate(
            model=model,
            dataloader=val_loader,
            criterion=criterion,
            device=device,
            max_batches=max_val_batches,
        )

        val_auc = val_metrics["macro_auc"]
        val_f1 = val_metrics["macro_f1"]
        current_lr = optimizer.param_groups[0]["lr"]

        scheduler.step(val_auc)
        epoch_duration = time.time() - epoch_start

        logger.info(
            f"Epoch [{epoch:02d}/{epochs:02d}] "
            f"Train Loss: {train_loss:.4f} | "
            f"Val Loss: {val_loss:.4f} | "
            f"Val Macro-AUC: {val_auc:.4f} | "
            f"Val Macro-F1: {val_f1:.4f} | "
            f"LR: {current_lr:.6f} | "
            f"Time: {epoch_duration:.1f}s"
        )
        logger.info(
            f"  Per-class Val AUC: " + " | ".join(f"{c}: {val_metrics['per_class_auc'].get(c, 0):.4f}" for c in TARGET_CLASSES)
        )

        epoch_record = {
            "epoch": epoch,
            "train_loss": train_loss,
            "val_loss": val_loss,
            "val_macro_auc": val_auc,
            "val_macro_f1": val_f1,
            "per_class_auc": val_metrics["per_class_auc"],
            "per_class_f1": val_metrics["per_class_f1"],
            "learning_rate": current_lr,
            "epoch_duration_sec": epoch_duration,
        }
        history.append(epoch_record)

        # Checkpoint best model
        if val_auc > best_val_auc and not args.smoke_test:
            best_val_auc = val_auc
            best_epoch = epoch
            ckpt_name = f"{args.model_type}_best.pt" if args.model_type != "baseline" else "baseline_1dcnn_best.pt"
            best_ckpt_path = os.path.join(args.checkpoint_dir, ckpt_name)
            torch.save(
                {
                    "epoch": epoch,
                    "model_name": args.model_type,
                    "model_class": model.__class__.__name__,
                    "model_state_dict": model.state_dict(),
                    "optimizer_state_dict": optimizer.state_dict(),
                    "val_macro_auc": val_auc,
                    "val_loss": val_loss,
                    "val_metrics": val_metrics,
                    "classes": TARGET_CLASSES,
                    "model_config": {
                        "in_channels": 12,
                        "num_classes": 5,
                        "base_filters": args.base_filters,
                        "dropout": args.dropout,
                    },
                },
                best_ckpt_path,
            )
            logger.info(f"  --> Saved new best checkpoint to {best_ckpt_path} (Val Macro-AUC: {best_val_auc:.4f})")

    total_duration = time.time() - start_total_time
    logger.info("=" * 60)
    logger.info(f"Training Complete! Total Time: {total_duration:.1f}s")
    if not args.smoke_test:
        logger.info(f"Best Epoch: {best_epoch} with Val Macro-AUC: {best_val_auc:.4f}")

    if device.type == "cuda":
        max_vram_used = torch.cuda.max_memory_allocated(0) / (1024 ** 2)
        logger.info(f"Peak VRAM used: {max_vram_used:.1f} MB (within 4,096 MB budget)")

    # Save history
    if args.smoke_test:
        output_history_file = f"reports/{args.model_type}_smoke_history.json"
    elif args.history_file == "reports/baseline_training_history.json" and args.model_type != "baseline":
        output_history_file = f"reports/{args.model_type}_training_history.json"
    else:
        output_history_file = args.history_file

    with open(output_history_file, "w") as f:
        json.dump(
            {
                "model_type": args.model_type,
                "smoke_test": args.smoke_test,
                "epochs": epochs,
                "batch_size": args.batch_size,
                "learning_rate": args.lr,
                "best_epoch": best_epoch,
                "best_val_auc": best_val_auc,
                "total_duration_sec": total_duration,
                "history": history,
            },
            f,
            indent=2,
        )
    logger.info(f"Training history saved to {output_history_file}")
    return history


def parse_args():
    parser = argparse.ArgumentParser(description="Train 1D ECG Models on PTB-XL")
    parser.add_argument(
        "--model-type",
        type=str,
        default="baseline",
        choices=["baseline", "resnet", "attention"],
        help="Model architecture: baseline (Baseline1DCNN), resnet (ResNet1D), attention (Attention1DCNN)",
    )
    parser.add_argument("--data-dir", type=str, default="data/raw/ptb-xl")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--base-filters", type=int, default=32)
    parser.add_argument("--dropout", type=float, default=0.25)
    parser.add_argument("--norm-method", type=str, default="dataset")
    parser.add_argument("--num-workers", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", type=str, default="cuda")
    parser.add_argument("--checkpoint-dir", type=str, default="checkpoints")
    parser.add_argument("--history-file", type=str, default="reports/baseline_training_history.json")
    parser.add_argument("--cache-ram", action="store_true", default=True, help="Cache preprocessed tensors in RAM for fast multi-epoch training")
    parser.add_argument("--no-cache-ram", dest="cache_ram", action="store_false", help="Disable RAM cache (lazy load each epoch)")
    parser.add_argument("--smoke-test", action="store_true", help="Run 1 epoch with 5 mini-batches for validation")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_training(args)
