package ua.birds.recognition;

import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import javax.imageio.ImageIO;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

@Service
public class ThumbnailService {
    private static final Logger logger = LoggerFactory.getLogger(ThumbnailService.class);
    private static final int MAX_SIDE = 360;

    public byte[] jpeg(byte[] source) {
        try {
            BufferedImage input = ImageIO.read(new ByteArrayInputStream(source));
            if (input == null) {
                logger.warn("Unable to decode image for history thumbnail");
                return null;
            }

            double scale = Math.min(
                1d,
                MAX_SIDE / (double) Math.max(input.getWidth(), input.getHeight())
            );
            int width = Math.max(1, (int) (input.getWidth() * scale));
            int height = Math.max(1, (int) (input.getHeight() * scale));
            var output = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);

            Graphics2D graphics = output.createGraphics();
            try {
                graphics.setRenderingHint(
                    RenderingHints.KEY_INTERPOLATION,
                    RenderingHints.VALUE_INTERPOLATION_BILINEAR
                );
                graphics.drawImage(
                    input,
                    0,
                    0,
                    output.getWidth(),
                    output.getHeight(),
                    Color.WHITE,
                    null
                );
            } finally {
                graphics.dispose();
            }

            var bytes = new ByteArrayOutputStream();
            ImageIO.write(output, "jpg", bytes);
            return bytes.toByteArray();
        } catch (IOException exception) {
            logger.warn("Unable to create history thumbnail", exception);
            return null;
        }
    }
}
