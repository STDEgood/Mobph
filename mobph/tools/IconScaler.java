import javax.imageio.ImageIO;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.File;

public class IconScaler {
    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: IconScaler <input.png> <res_dir>");
            System.exit(1);
        }
        File input = new File(args[0]);
        File resDir = new File(args[1]);

        String[] dens = {"mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"};
        int[] sizes = {48, 72, 96, 144, 192};

        BufferedImage src = ImageIO.read(input);
        if (src == null) {
            System.err.println("Cannot read image: " + input);
            System.exit(2);
        }
        System.out.println("Source: " + src.getWidth() + "x" + src.getHeight());

        for (int i = 0; i < sizes.length; i++) {
            int size = sizes[i];
            File dir = new File(resDir, "mipmap-" + dens[i]);
            dir.mkdirs();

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

            File out = new File(dir, "ic_launcher.png");
            ImageIO.write(scaled, "png", out);
            System.out.println("  " + out.getPath());
        }
        System.out.println("OK");
    }
}