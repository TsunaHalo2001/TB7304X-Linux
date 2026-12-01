/*
 * dmabuftag: passthrough element that marks raw video caps as
 * memory:DMABuf. GStreamer 1.22 v4l2codecs decoders output dma-buf backed
 * buffers with plain caps, while waylandsink only accepts NV12 through the
 * DMABuf caps feature. Inserting this element lets the compositor import
 * decoder frames directly (zero copy).
 *
 *   ... ! v4l2slh264dec ! dmabuftag ! waylandsink
 */
#include <gst/gst.h>
#include <gst/base/gstbasetransform.h>
#include <gst/allocators/gstdmabuf.h>

#define DMABUF_FEATURE "memory:DMABuf"

typedef struct { GstBaseTransform parent; } GstDmabufTag;
typedef struct { GstBaseTransformClass parent_class; } GstDmabufTagClass;

G_DEFINE_TYPE(GstDmabufTag, gst_dmabuf_tag, GST_TYPE_BASE_TRANSFORM)

static GstStaticPadTemplate sink_t = GST_STATIC_PAD_TEMPLATE("sink", GST_PAD_SINK,
	GST_PAD_ALWAYS, GST_STATIC_CAPS("video/x-raw"));
static GstStaticPadTemplate src_t = GST_STATIC_PAD_TEMPLATE("src", GST_PAD_SRC,
	GST_PAD_ALWAYS, GST_STATIC_CAPS("video/x-raw(" DMABUF_FEATURE ")"));

static GstCaps *transform_caps(GstBaseTransform *bt, GstPadDirection dir,
			       GstCaps *caps, GstCaps *filter)
{
	GstCaps *out = gst_caps_new_empty();
	guint i, n = gst_caps_get_size(caps);

	for (i = 0; i < n; i++) {
		GstCapsFeatures *f = gst_caps_get_features(caps, i);
		GstStructure *st;

		/*
		 * Upstream only gets what downstream accepts as dma-buf, so that
		 * converters stay in passthrough instead of picking a sysmem format.
		 */
		if (dir == GST_PAD_SRC &&
		    !(f && gst_caps_features_contains(f, DMABUF_FEATURE)) &&
		    !(f && gst_caps_features_is_any(f)))
			continue;
		st = gst_structure_copy(gst_caps_get_structure(caps, i));
		gst_caps_append_structure_full(out, st, dir == GST_PAD_SINK ?
			gst_caps_features_new(DMABUF_FEATURE, NULL) :
			gst_caps_features_new_empty());	/* system memory */
	}
	if (filter) {
		GstCaps *t = gst_caps_intersect_full(filter, out, GST_CAPS_INTERSECT_FIRST);
		gst_caps_unref(out);
		out = t;
	}
	return out;
}

static GstFlowReturn transform_ip(GstBaseTransform *bt, GstBuffer *buf)
{
	if (gst_buffer_n_memory(buf) && !gst_is_dmabuf_memory(gst_buffer_peek_memory(buf, 0)))
		GST_WARNING_OBJECT(bt, "buffer is not dma-buf backed");
	return GST_FLOW_OK;
}

static void gst_dmabuf_tag_class_init(GstDmabufTagClass *klass)
{
	GstElementClass *ec = GST_ELEMENT_CLASS(klass);
	GstBaseTransformClass *bc = GST_BASE_TRANSFORM_CLASS(klass);

	gst_element_class_set_static_metadata(ec, "DMABuf caps tagger", "Filter/Video",
		"Marks dma-buf backed raw video as memory:DMABuf", "TB-7304X");
	gst_element_class_add_static_pad_template(ec, &sink_t);
	gst_element_class_add_static_pad_template(ec, &src_t);
	bc->transform_caps = transform_caps;
	bc->transform_ip = transform_ip;
	bc->passthrough_on_same_caps = FALSE;
	bc->transform_ip_on_passthrough = TRUE;
}

static void gst_dmabuf_tag_init(GstDmabufTag *self)
{
	gst_base_transform_set_passthrough(GST_BASE_TRANSFORM(self), TRUE);
	gst_base_transform_set_prefer_passthrough(GST_BASE_TRANSFORM(self), TRUE);
}

static gboolean plugin_init(GstPlugin *p)
{
	return gst_element_register(p, "dmabuftag", GST_RANK_NONE, gst_dmabuf_tag_get_type());
}

#define PACKAGE "dmabuftag"
GST_PLUGIN_DEFINE(GST_VERSION_MAJOR, GST_VERSION_MINOR, dmabuftag,
	"Mark dma-buf video caps", plugin_init, "1.0", "LGPL", "dmabuftag", "local")
