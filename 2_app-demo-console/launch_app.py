# ###########################################################################
#
# CLOUDERA APPLIED MACHINE LEARNING PROTOTYPE (AMP)
# Once-Only Principle Demo - launch the demo console (Streamlit)
# on the CML application port.
#
# ###########################################################################

!streamlit run app/demo_console.py --server.port $CDSW_APP_PORT --server.address 127.0.0.1 --server.enableCORS false --server.enableXsrfProtection false --browser.gatherUsageStats false
