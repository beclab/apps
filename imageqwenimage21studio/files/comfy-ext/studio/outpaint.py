"""Intermediate frames for large masked outpainting in Studio."""

import math


def _crop_axis(start, end, length, extra):
    span = min(length, 1.72 * (end - start))
    span = min(length, math.ceil((span + (length - span) * extra) / 16) * 16)
    offset = min(length - span, max(0, (start + end - span) // 2))
    return offset, span


class StudioOutpaintCrop:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "mask": ("MASK",)},
                "optional": {"extra": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 1.0})}}

    RETURN_TYPES = ("IMAGE", "MASK", "INT", "INT")
    RETURN_NAMES = ("image", "mask", "x", "y")
    FUNCTION = "crop"
    CATEGORY = "studio"

    def crop(self, image, mask, extra=0.0):
        _, height, width, _ = image.shape
        known = mask[0] < 0.5
        rows = known.any(dim=1).nonzero().flatten()
        cols = known.any(dim=0).nonzero().flatten()
        if not rows.numel() or not cols.numel():
            raise ValueError("Wide outpaint needs a visible region in the source mask")
        x, w = _crop_axis(cols[0].item(), cols[-1].item() + 1, width, extra)
        y, h = _crop_axis(rows[0].item(), rows[-1].item() + 1, height, extra)
        return image[:, y:y + h, x:x + w, :], mask[:, y:y + h, x:x + w], x, y


class StudioOutpaintGuide:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"canvas": ("IMAGE",), "inner": ("IMAGE",), "x": ("INT",), "y": ("INT",),
                             "source_mask": ("MASK",)},
                "optional": {"origin_x": ("INT", {"default": 0}), "origin_y": ("INT", {"default": 0})}}

    RETURN_TYPES = ("IMAGE", "MASK")
    FUNCTION = "guide"
    CATEGORY = "studio"

    def guide(self, canvas, inner, x, y, source_mask, origin_x=0, origin_y=0):
        import torch
        import torch.nn.functional as F

        _, height, width, _ = canvas.shape
        _, inner_h, inner_w, _ = inner.shape
        x -= origin_x
        y -= origin_y
        cols = torch.arange(width, device=inner.device) - x
        rows = torch.arange(height, device=inner.device) - y

        def reflect(indices, length):
            period = 2 * length
            wrapped = indices.remainder(period)
            return torch.minimum(wrapped, period - 1 - wrapped)

        reflected = inner[:, reflect(rows, inner_h)[:, None], reflect(cols, inner_w)[None, :], :]
        # Low frequencies carry the palette and the contour direction into the next pass.
        reduced = F.interpolate(reflected.movedim(-1, 1), scale_factor=0.125, mode="area")
        soft = F.avg_pool2d(F.pad(reduced, (4, 4, 4, 4), mode="replicate"), 9, stride=1)
        guide = F.interpolate(soft, size=(height, width), mode="bilinear", align_corners=False).movedim(1, -1)
        guide[:, y:y + inner_h, x:x + inner_w, :] = inner

        feather = max(1, round(min(inner_w, inner_h) * 0.13))

        def retained(indices, offset, length, total):
            weight = torch.ones_like(indices, dtype=inner.dtype)
            if offset > 0:
                weight = torch.minimum(weight, indices / feather)
            if offset + length < total:
                weight = torch.minimum(weight, (length - 1 - indices) / feather)
            return weight.clamp(0, 1)

        keep = retained(cols, x, inner_w, width)[None, :] * retained(rows, y, inner_h, height)[:, None]
        outer_mask = (1 - keep.square() * (3 - 2 * keep)).unsqueeze(0)
        return guide, outer_mask * source_mask.to(outer_mask)


class StudioOutpaintColor:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "reference": ("IMAGE",), "mask": ("MASK",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "match"
    CATEGORY = "studio"

    def match(self, image, reference, mask):
        import torch

        luminance = image.new_tensor([0.2126, 0.7152, 0.0722])
        step = max(1, math.ceil(max(reference.shape[1:3]) / 128))
        samples = reference[:, ::step, ::step, :3].to(image).float().reshape(-1, 3)
        sample_light = samples @ luminance.float()
        sample_color = samples[:, [0, 2]] - samples[:, 1:2]
        quantiles = samples.new_tensor([0.02, 0.98])
        bounds = []
        for level in range(6):
            nearby = sample_color[(sample_light - level / 5).abs() <= 0.17]
            bounds.append(torch.quantile(nearby if nearby.shape[0] >= 64 else sample_color, quantiles, dim=0))
        bounds = torch.stack(bounds)
        light = (image @ luminance).clamp(0, 1) * 5
        lower = light.long().clamp(max=4)
        low, high = bounds[lower].lerp(bounds[lower + 1], (light - lower)[..., None, None]).unbind(-2)
        color = image[..., [0, 2]] - image[..., 1:2]
        # Compress outlying colors toward the source's range at similar brightness.
        # Preserve luminance and keep the original outside the edit mask.
        excess = torch.clamp(color, low - 0.015, high + 0.015) - color
        r, b = excess.unbind(-1)
        delta = torch.stack((r, torch.zeros_like(r), b), dim=-1)
        delta -= (delta @ luminance.float()).unsqueeze(-1)
        return ((image + delta * mask.to(image).unsqueeze(-1) * 0.9).clamp(0, 1),)


NODE_CLASS_MAPPINGS = {
    "StudioOutpaintColor": StudioOutpaintColor,
    "StudioOutpaintCrop": StudioOutpaintCrop,
    "StudioOutpaintGuide": StudioOutpaintGuide,
}
