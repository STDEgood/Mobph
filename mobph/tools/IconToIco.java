import javax.imageio.ImageIO;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

public class IconToIco {
    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: IconToIco <input.png> <output.ico>");
            System.exit(1);
        }
        File input = new File(args[0]);
        File output = new File(args[1]);

        BufferedImage src = ImageIO.read(input);
        if (src == null) {
            System.err.println("Cannot read image: " + input);
            System.exit(2);
        }
        System.out.println("Source: " + src.getWidth() + "x" + src.getHeight());

        int[] sizes = {16, 24, 32, 48, 64, 128, 256};
        List<byte[]> pngs = new ArrayList<>();
        List<Integer> dims = new ArrayList<>();

        for (int size : sizes) {
            BufferedImage scaled = new BufferedImage(size, size,
                                                     BufferedImage.TYPE_INT_ARGB);
            Graphics2D g = scaled.createGraphics();
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION,
                               RenderingHints.VALUE_INTERPOLATION_BICUBIC);
            g.setRenderingHint(RenderingHints.KEY_RENDERING,
                               RenderingHints.VALUE_RENDER_QUALITY);
            g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,
                               RenderingHints.VALUE_ANTIALIAS_ON);
            g.drawImage(src, 0, 0, size, size, null);
            g.dispose();

            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            ImageIO.write(scaled, "png", baos);
            pngs.add(baos.toByteArray());
            dims.add(size);
        }

        // 组装 ICO 文件
        ByteBuffer header = ByteBuffer.allocate(6 + 16 * pngs.size());
        header.order(ByteOrder.LITTLE_ENDIAN);
        header.putShort((short) 0);              // reserved
        header.putShort((short) 1);              // type = icon
        header.putShort((short) pngs.size());    // count

        int offset = 6 + 16 * pngs.size();
        for (int i = 0; i < pngs.size(); i++) {
            int size = dims.get(i);
            byte[] data = pngs.get(i);
            header.put((byte) (size >= 256 ? 0 : size));
            header.put((byte) (size >= 256 ? 0 : size));
            header.put((byte) 0);                // color count
            header.put((byte) 0);                // reserved
            header.putShort((short) 1);          // planes
            header.putShort((short) 32);         // bits per pixel
            header.putInt(data.length);
            header.putInt(offset);
            offset += data.length;
        }

        ByteArrayOutputStream buf = new ByteArrayOutputStream();
        buf.write(header.array());
        for (byte[] data : pngs) {
            buf.write(data);
        }
        Files.write(output.toPath(), buf.toByteArray());

        System.out.println("ICO: " + output.getPath() + " (" + pngs.size() + " sizes)");
        System.out.println("OK");
    }
}