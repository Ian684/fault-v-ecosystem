            /* cursor[3] stays zero. Only frames in the requested suffix reach FC1.
             * Earlier samples still contribute to all causal histories. */
            if (j == 2 && i >= count - WINDOW) {
                const int8_t *frame = scratch + ring_offsets[3];
                if (GAP) {
                    for (size_t lane = 0; lane < CHANNELS; ++lane)
                        partial[lane] += frame[lane];
                } else {
                    size_t index = (i - (count - WINDOW)) / STRIDE;
                    for (size_t unit = 0; unit < HIDDEN; ++unit) {
                        const int8_t *row = fc1_weight + (unit * FRAMES + index) * CHANNELS;
                        for (size_t lane = 0; lane < CHANNELS; ++lane)
                            partial[unit] += frame[lane] * row[lane];
                    }
                }
            }
        }
    }
    int8_t hidden[HIDDEN];
    for (size_t unit = 0; unit < HIDDEN; ++unit) {
        int32_t sum = fc1_bias[unit];
        if (GAP) {
            for (size_t lane = 0; lane < CHANNELS; ++lane)
                sum += partial[lane] * fc1_weight[unit * CHANNELS + lane];
        } else {
            sum += partial[unit];
        }
        hidden[unit] = relu_requantize(sum, hidden_quant);
    }
