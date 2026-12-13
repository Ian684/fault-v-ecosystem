            if (j == 2 && ++cursor[3] == FRAMES)
                cursor[3] = 0;
        }
    }

    /* The final ring is frame-major. GAP uses exact per-channel sums as in the export. */
    const int8_t *frames = scratch + ring_offsets[3];
    int32_t sums[GAP ? CHANNELS : 1];
    if (GAP)
        for (size_t lane = 0; lane < CHANNELS; ++lane) {
            int32_t total = 0;
            for (size_t frame = 0; frame < FRAMES; ++frame)
                total += frames[frame * CHANNELS + lane];
            sums[lane] = total;
        }
    int8_t hidden[HIDDEN];
    const int8_t *weight = fc1_weight;
    for (size_t unit = 0; unit < HIDDEN; ++unit) {
        int32_t sum = fc1_bias[unit];
        if (GAP) {
            for (size_t lane = 0; lane < CHANNELS; ++lane)
                sum += sums[lane] * *weight++;
        } else {
            size_t slot = cursor[3];
            for (size_t frame = 0; frame < FRAMES; ++frame) {
                for (size_t lane = 0; lane < CHANNELS; ++lane)
                    sum += frames[slot * CHANNELS + lane] * *weight++;
                if (++slot == FRAMES)
                    slot = 0;
            }
        }
        hidden[unit] = relu_requantize(sum, hidden_quant);
    }
